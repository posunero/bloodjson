#define PY_SSIZE_T_CLEAN
#include <Python.h>
#include <string.h>
#include "bj.h"

// C representation of bloodjson.Token (core/document.blood). All offsets,
// lengths, numeric values and container sizes were computed by Blood.
typedef struct {
    uint32_t tag;
    uint32_t size;
    uint64_t data;
} Token;

enum {
    BJ_NULL, BJ_FALSE, BJ_TRUE, BJ_INT, BJ_BIG, BJ_FLOAT, BJ_STRING,
    BJ_ESCAPED, BJ_SURROGATE, BJ_ARRAY, BJ_OBJECT, BJ_ASCII
};
_Static_assert(sizeof(Token) == 16, "incompatible Blood token layout");

typedef struct {
    const char *src;
    Py_ssize_t len;
    PyObject *result;
    PyObject *unicode_input;
} Context;

// UTF-8 is valid, so the number of leading bytes is the character count.
// A document is at most UINT32_MAX bytes long.
static inline uint32_t char_count(const char *s, size_t size) {
    uint32_t n = 0;
    for (size_t i = 0; i < size; ++i) n += (s[i] & 0xc0) != 0x80;
    return n;
}

typedef struct {
    const char *src, *decoded;
    PyObject *original;
    size_t byte_pos;
    Py_ssize_t char_pos;
} Strings;

// The input to this function is already validated. Start with 4-byte
// code units for short mixed strings, then let CPython compact once.
// This avoids resizing the Unicode object each time a wider code point
// follows an ASCII/Latin-1/BMP prefix.
static PyObject *mixed_string(const uint8_t *s, size_t size) {
    Py_UCS4 chars[128];
    size_t used = 0;
    for (size_t i = 0; i < size;) {
        uint32_t c = s[i++];
        if (c >= 0xc0) {
            // Defensive tail guard even if the token stream is corrupted.
            unsigned extra = 1 + (c >= 0xe0) + (c >= 0xf0);
            if (size - i < extra)
                return PyUnicode_DecodeUTF8((const char *)s, (Py_ssize_t)size, "surrogatepass");
            if (c < 0xe0) {
                c &= 0x1f;
            } else {
                if (c < 0xf0) {
                    c &= 0x0f;
                } else {
                    c = ((c & 7) << 6) | (s[i++] & 63);
                }
                c = (c << 6) | (s[i++] & 63);
            }
            c = (c << 6) | (s[i++] & 63);
        }
        chars[used++] = c;
    }
    return PyUnicode_FromKindAndData(PyUnicode_4BYTE_KIND, chars, (Py_ssize_t)used);
}

static inline const char *string_data(const Token *t, const Strings *s) {
    return (t->tag == BJ_STRING || t->tag == BJ_ASCII ? s->src : s->decoded) + t->data;
}

static inline PyObject *make_string(const Token *t, Strings *s) {
    const char *data = string_data(t, s);
    size_t n = t->size;
    if (t->tag == BJ_ASCII) {
        if (n == 1) return PyUnicode_FromOrdinal((uint8_t)data[0]);
        PyObject *out = PyUnicode_New((Py_ssize_t)n, 127);
        if (out && n) memcpy(PyUnicode_1BYTE_DATA(out), data, n);
        return out;
    }
    // For long unescaped Unicode strings, slice the original Python
    // text. A monotonic cursor avoids rescanning previously visited bytes.
    // Object keys can be visited out of order, in which case decode below.
    if (t->tag == BJ_STRING && n >= 24 && s->original && t->data >= s->byte_pos) {
        Py_ssize_t start = s->char_pos + char_count(s->src + s->byte_pos, t->data - s->byte_pos);
        s->byte_pos = t->data + n;
        s->char_pos = start + char_count(data, n);
        return PyUnicode_Substring(s->original, start, s->char_pos);
    }
    if (n <= 128)
        return mixed_string((const uint8_t *)data, n);
    return PyUnicode_DecodeUTF8(data, (Py_ssize_t)n, t->tag == BJ_SURROGATE ? "surrogatepass" : NULL);
}

// One bounded key memo per document. Slots own their str even if a
// duplicate object member subsequently discards an entire nested dict.
typedef struct {
    PyObject *key;
    const char *p;
    uint32_t length;
} Key;

typedef struct {
    uint64_t used[4];
    Key slots[256];
} Keys;

static inline unsigned key_slot(const char *s, uint32_t n) {
    uint32_t h;
    if (n >= 4) {
        uint32_t a, b;
        memcpy(&a, s, 4);
        memcpy(&b, s + n - 4, 4);
        h = (a + n) ^ (b * 33u);
    } else {
        h = n;
        for (uint32_t i = 0; i < n; ++i) h = h * 257u + (uint8_t)s[i];
    }
    return (h * 2654435761u) >> 24;
}

static inline PyObject *member_name(Keys *cache, const Token *t, Strings *strings) {
    const char *s = string_data(t, strings);
    unsigned first = key_slot(s, t->size);
    // Bound the work on collisions. The full byte comparison is essential:
    // different names can have identical prefixes, suffixes and lengths.
    for (unsigned probe = 0; probe < 4; ++probe) {
        unsigned i = (first + probe) & 255;
        uint64_t bit = UINT64_C(1) << (i & 63);
        uint64_t *used = &cache->used[i >> 6];
        Key *slot = &cache->slots[i];
        if (*used & bit) {
            if (slot->length == t->size && memcmp(slot->p, s, t->size) == 0)
                return slot->key;
            if (probe < 3) continue;
            Py_DECREF(slot->key);
            *used &= ~bit;
        }
        PyObject *obj = make_string(t, strings);
        if (obj == NULL) return NULL;
        *used |= bit;
        *slot = (Key){obj, s, t->size};
        return obj;
    }
    Py_UNREACHABLE();
}

static void clear_keys(Keys *cache) {
    for (unsigned group = 0; group < 4; ++group) {
        for (uint64_t bits = cache->used[group]; bits; bits &= bits - 1)
            Py_DECREF(cache->slots[group * 64 + (unsigned)__builtin_ctzll(bits)].key);
    }
}

static PyObject *big_integer(const char *src, const Token *t) {
    // The CPython converter takes a NUL-terminated string and respects the
    // interpreter's integer digit limit. The input slice has no terminator.
    PyObject *digits = PyBytes_FromStringAndSize(src + t->data, t->size);
    if (digits == NULL) return NULL;
    PyObject *value = PyLong_FromString(PyBytes_AS_STRING(digits), NULL, 10);
    Py_DECREF(digits);
    return value;
}

static inline __attribute__((always_inline))
PyObject *scalar(const Token *t, Strings *strings) {
    static PyObject *const literals[] = {Py_None, Py_False, Py_True};
    if (t->tag <= BJ_TRUE) return Py_NewRef(literals[t->tag]);
    switch (t->tag) {
        case BJ_INT: return PyLong_FromLongLong((int64_t)t->data);
        case BJ_BIG: return big_integer(strings->src, t);
        case BJ_FLOAT: {
            double value;
            memcpy(&value, &t->data, sizeof(value));
            return PyFloat_FromDouble(value);
        }
        case BJ_ARRAY: return PyList_New(0);  // empty child in a flat array
        case BJ_OBJECT: return PyDict_New();
        default: return make_string(t, strings);
    }
}

// Each active frame owns one unfinished container. Attach it to its parent
// only when complete. No borrowed Python references survive a callback.
typedef struct {
    PyObject *container;
    const Token *key;  // NULL for lists
    uint32_t used, count;
} Frame;

int32_t bj_build(uint64_t handle, const Token *nodes, size_t count,
                 const uint8_t *text, size_t text_len) {
    (void)text_len;
    Context *ctx = (Context *)(uintptr_t)handle;
    Strings strings = {ctx->src, (const char *)text, ctx->unicode_input, 0, 0};
    const Token *p = nodes;
    Keys keys;
    memset(keys.used, 0, sizeof(keys.used));
    Frame local[32];
    Frame *stack = local;
    size_t depth = 0, capacity = 32;
    PyObject *value = NULL;

    while (p < nodes + count) {
        const Token *t = p++;
        if (t->tag == BJ_ARRAY || t->tag == BJ_OBJECT) {
            if (t->tag == BJ_ARRAY) {
                value = PyList_New(t->size);
            } else {
                // This CPython-specific helper is available on 3.10–3.15.
                // Leave newer versions on the public constructor by default.
#if PY_VERSION_HEX < 0x03100000
                value = t->size > 5 ? _PyDict_NewPresized(t->size) : PyDict_New();
#else
                value = PyDict_New();
#endif
            }
            if (value == NULL) goto fail;
            // When the span is exactly one token per item there are no
            // nonempty subtrees. Fill the exact-sized list in one tight loop.
            if (t->tag == BJ_ARRAY && t->data == (size_t)(p - nodes) + t->size) {
                for (uint32_t i = 0; i < t->size; ++i) {
                    PyObject *item = scalar(p++, &strings);
                    if (item == NULL) {
                        Py_DECREF(value);
                        goto fail;
                    }
                    PyList_SET_ITEM(value, i, item);
                }
            } else if (t->size != 0) {
                if (depth == capacity) {
                    capacity *= 2;
                    Frame *larger = PyMem_Malloc(capacity * sizeof(Frame));
                    if (larger == NULL) {
                        Py_DECREF(value);
                        PyErr_NoMemory();
                        goto fail;
                    }
                    memcpy(larger, stack, depth * sizeof(Frame));
                    if (stack != local) PyMem_Free(stack);
                    stack = larger;
                }
                const Token *key = t->tag == BJ_OBJECT ? p++ : NULL;
                stack[depth++] = (Frame){value, key, 0, t->size};
                continue;
            }
        } else {
            value = scalar(t, &strings);
            if (value == NULL) goto fail;
        }

        for (;;) {
            if (depth == 0) {
                if (stack != local) PyMem_Free(stack);
                clear_keys(&keys);
                ctx->result = value;
                return 1;
            }
            Frame *parent = &stack[depth - 1];
            if (parent->key == NULL) {
                PyList_SET_ITEM(parent->container, parent->used, value);
            } else {
                // Cache names across related objects, skip one-off root keys
                // and large dictionaries that churn through the entire memo.
                int memoize = depth > 1 && parent->count <= 64;
                PyObject *key = memoize ? member_name(&keys, parent->key, &strings)
                                        : make_string(parent->key, &strings);
                int rc = key ? PyDict_SetItem(parent->container, key, value) : -1;
                if (!memoize) Py_XDECREF(key);
                Py_DECREF(value);
                if (rc < 0) goto fail;
            }
            if (++parent->used != parent->count) {
                if (parent->key != NULL) parent->key = p++;
                break;
            }
            value = parent->container;
            depth--;
        }
    }
    PyErr_SetString(PyExc_SystemError, "incomplete Blood token stream");
fail:
    clear_keys(&keys);
    while (depth != 0) Py_DECREF(stack[--depth].container);
    if (stack != local) PyMem_Free(stack);
    return -1;
}

// Error positions in Blood are bytes. JSONDecodeError expects a character
// index, so only the error path needs to translate it and construct doc.
int32_t bj_error(uint64_t handle, uint64_t at, const uint8_t *msg, size_t size) {
    Context *ctx = (Context *)(uintptr_t)handle;
    PyObject *doc = ctx->unicode_input && PyUnicode_CheckExact(ctx->unicode_input)
                  ? Py_NewRef(ctx->unicode_input)
                  : PyUnicode_DecodeUTF8(ctx->src, ctx->len, NULL);
    if (doc == NULL) return -1;
    Py_ssize_t pos = char_count(ctx->src, Py_MIN(at, (size_t)ctx->len));
    PyObject *json = PyImport_ImportModule("json");
    PyObject *cls = json ? PyObject_GetAttrString(json, "JSONDecodeError") : NULL;
    Py_XDECREF(json);
    if (cls != NULL) {
        PyObject *exc = PyObject_CallFunction(cls, "s#On", msg, (Py_ssize_t)size, doc, pos);
        if (exc != NULL) {
            PyErr_SetObject(cls, exc);
            Py_DECREF(exc);
        }
        Py_DECREF(cls);
    }
    Py_DECREF(doc);
    return -1;
}

static PyObject *loads(PyObject *module, PyObject *obj) {
    (void)module;
    Context ctx = {0};
    PyObject *snapshot = NULL;
    if (PyUnicode_Check(obj)) {
        ctx.unicode_input = obj;
        ctx.src = PyUnicode_AsUTF8AndSize(obj, &ctx.len);
        if (ctx.src == NULL) return NULL;
    } else {
        if (!PyBytes_Check(obj)) {
            if (!PyObject_CheckBuffer(obj)) {
                PyErr_Format(PyExc_TypeError, "expected str or bytes-like input, got %.200s",
                             Py_TYPE(obj)->tp_name);
                return NULL;
            }
            // Blood borrows immutable bytes for the entire parse and build.
            snapshot = PyBytes_FromObject(obj);
            if (snapshot == NULL) return NULL;
            obj = snapshot;
        }
        ctx.src = PyBytes_AS_STRING(obj);
        ctx.len = PyBytes_GET_SIZE(obj);
    }
    if ((size_t)ctx.len > UINT32_MAX) {
        Py_XDECREF(snapshot);
        PyErr_SetString(PyExc_OverflowError, "JSON input exceeds 4 GiB minus one byte");
        return NULL;
    }
    // PyUnicode_AsUTF8AndSize returns strict UTF-8 or raises before here.
    // Buffers from all other sources must pass the Blood UTF-8 validator.
    int32_t rc = bj_parse((uintptr_t)&ctx, (const uint8_t *)ctx.src,
                          (size_t)ctx.len, ctx.unicode_input != NULL);
    if (rc == 0) {
        // A trapped Blood export returns zero. Successful callbacks return
        // one, and Python errors are already set by callbacks returning -1.
        if (blood_last_trap_code())
            PyErr_Format(PyExc_RuntimeError, "Blood runtime trap: %s", blood_last_trap_msg());
        else
            PyErr_SetString(PyExc_SystemError, "unexpected Blood return code");
        Py_CLEAR(ctx.result);
    }
    Py_XDECREF(snapshot);
    return ctx.result;
}

static PyMethodDef methods[] = {
    {"loads", loads, METH_O, "loads(data, /)\n--\n\nDecode JSON from str or a UTF-8 buffer."},
    {NULL, NULL, 0, NULL}
};

static struct PyModuleDef module = {
    PyModuleDef_HEAD_INIT,
    .m_name = "bloodjson._native",
    .m_size = 0,
    .m_methods = methods,
};

PyMODINIT_FUNC PyInit__native(void) { return PyModule_Create(&module); }
