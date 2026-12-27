#define PY_SSIZE_T_CLEAN

// Optional access to the combined Unicode table in a freshly copied
// CPython dict. Compile against the interpreter's own layout, never a
// guessed struct. Other builds use the regular insertion path below.
#include <patchlevel.h>
#include <pyconfig.h>
#if !defined(BLOODJSON_PORTABLE_DICT) && !defined(Py_GIL_DISABLED) && !defined(Py_DEBUG) && \
    !defined(PYPY_VERSION) && PY_VERSION_HEX >= 0x030B0000 && PY_VERSION_HEX < 0x03100000
#  if defined(__has_include)
#    if __has_include("internal/pycore_dict.h")
#      define Py_BUILD_CORE_MODULE
#      define BJ_DICT_COPY 1
#    endif
#  endif
#endif
#include <Python.h>
#include <string.h>
#include "bj.h"
#ifndef BJ_DICT_COPY
#  define BJ_DICT_COPY 0
#else
#  include "internal/pycore_dict.h"
#endif

// C representation of bloodjson.Token (core/document.blood). All offsets,
// lengths, numeric values and container sizes were computed by Blood.
typedef struct {
    uint32_t tag;
    uint32_t size;
    uint64_t data;
} Token;

enum {
    BJ_NULL, BJ_FALSE, BJ_TRUE, BJ_INT, BJ_BIG, BJ_FLOAT, BJ_STRING,
    BJ_ESCAPED, BJ_SURROGATE, BJ_ARRAY, BJ_OBJECT, BJ_ASCII,
    BJ_ESC_ASCII, BJ_REFERENCE, BJ_ROW, BJ_NESTED_ROW, BJ_TEMPLATE
};
enum { TEMPLATE_LIMIT = 256, LOCAL_CHARS = 512 };
_Static_assert(sizeof(Token) == 16, "incompatible Blood token layout");

// Only exact immutable Python str objects live between calls. Keep the
// memo in the extension module's state, never in a process global. Keys
// own their bytes, so no input, token or mutable value is retained.
enum { KEY_BITS = 10, KEY_COUNT = 1 << KEY_BITS, KEY_PROBES = 3, KEY_BYTES = 64 };
typedef struct {
    struct { PyObject *name; uint64_t ends; } entries[KEY_COUNT];
} KeyCache;

typedef struct {
    const char *src;
    Py_ssize_t len;
    PyObject *result;
    PyObject *unicode_input;
    KeyCache *cache;
} Context;

// UTF-8 is valid, so the number of leading bytes is the character count.
// A document is at most UINT32_MAX bytes long.
static inline uint32_t char_count(const char *s, size_t size) {
    uint32_t n = 0;
    for (size_t i = 0; i < size; ++i) n += (s[i] & 0xc0) != 0x80;
    return n;
}

typedef struct {
    PyObject *source;
    Py_ssize_t start, end;
    int ready;
} Template;

typedef struct {
    const char *src, *decoded;
    PyObject *original;
    size_t byte_pos;
    Py_ssize_t char_pos;
    Template *templates;
    Context *ctx;
    const Token *nodes;
    size_t start;
#if BJ_DICT_COPY
    PyObject *columns;
    uint64_t first_key;
    uint64_t stable, changed;
    const Token *limit, *anchor;
#endif
} Builder;

// Blood has validated the input. Decode short mixed strings into a
// fixed scratch array and track the storage width in the same pass.
// Only multibyte code points can require more than ASCII storage.
static PyObject *mixed_string(const uint8_t *s, size_t size) {
    Py_UCS4 chars[LOCAL_CHARS];
    size_t used = 0;
    uint32_t wide = 0;
    for (size_t i = 0; i < size;) {
        uint32_t c = s[i++];
        if (c >= 0xc0) {
            // Defensive tail guard even if the token stream is corrupted.
            unsigned extra = 1u + (c >= 0xe0) + (c >= 0xf0);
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
            wide |= c;
        }
        chars[used++] = c;
    }
    if (used == 1) return PyUnicode_FromOrdinal((int)chars[0]);
    // OR preserves all width thresholds, but combining bits from
    // several code points may exceed Unicode's maximum.
    if (wide > 0xffff) wide = 0x10ffff;
    PyObject *out = PyUnicode_New((Py_ssize_t)used, wide);
    if (!out) return NULL;
    if (wide > 0xffff) {
        memcpy(PyUnicode_4BYTE_DATA(out), chars, used * sizeof(Py_UCS4));
    } else if (wide > 255) {
        Py_UCS2 *dst = PyUnicode_2BYTE_DATA(out);
        for (size_t i = 0; i < used; ++i) dst[i] = (Py_UCS2)chars[i];
    } else {
        Py_UCS1 *dst = PyUnicode_1BYTE_DATA(out);
        for (size_t i = 0; i < used; ++i) dst[i] = (Py_UCS1)chars[i];
    }
    return out;
}

static inline const char *string_data(const Token *t, const Builder *s) {
    return (t->tag == BJ_STRING || t->tag == BJ_ASCII ? s->src : s->decoded) + t->data;
}

static __attribute__((noinline)) PyObject *make_unicode(const Token *t, Builder *s) {
    const char *data = string_data(t, s);
    size_t n = t->size;
    // For long unescaped Unicode strings, slice the original Python
    // text. A monotonic cursor avoids rescanning previously visited bytes.
    // Only scan a gap up to the length of the substring. Sparse and
    // out-of-order Unicode fields are cheaper to decode directly.
    if (t->tag == BJ_STRING && n >= 24 && s->original &&
        t->data >= s->byte_pos && t->data - s->byte_pos <= n) {
        Py_ssize_t start = s->char_pos + char_count(s->src + s->byte_pos, t->data - s->byte_pos);
        s->byte_pos = t->data + n;
        s->char_pos = start + char_count(data, n);
        return PyUnicode_Substring(s->original, start, s->char_pos);
    }
    if (n <= LOCAL_CHARS)
        return mixed_string((const uint8_t *)data, n);
    return PyUnicode_DecodeUTF8(data, (Py_ssize_t)n, t->tag == BJ_SURROGATE ? "surrogatepass" : NULL);
}

static inline __attribute__((always_inline)) PyObject *make_string(const Token *t, Builder *s) {
    if (t->tag == BJ_ASCII || t->tag == BJ_ESC_ASCII) {
        const char *data = string_data(t, s);
        size_t n = t->size;
        if (n == 1) return PyUnicode_FromOrdinal((uint8_t)data[0]);
        PyObject *out = PyUnicode_New((Py_ssize_t)n, 127);
        if (out && n) memcpy(PyUnicode_1BYTE_DATA(out), data, n);
        return out;
    }
    return make_unicode(t, s);
}

// The first and last four bytes represent the whole name through
// length eight, including overlap. Pack shorter names without reading
// past their end. Length is compared separately on every cache hit.
static inline uint64_t key_ends(const char *s, uint32_t n) {
    if (n >= 4) {
        uint32_t a, b;
        memcpy(&a, s, 4);
        memcpy(&b, s + n - 4, 4);
        return ((uint64_t)b << 32) | a;
    }
    uint32_t a = 0;
    for (uint32_t i = 0; i < n; ++i) a = (a << 8) | (uint8_t)s[i];
    return a;
}

static inline unsigned key_slot(const char *s, uint32_t n, uint64_t ends) {
    uint32_t h = ((uint32_t)ends + n) ^ ((uint32_t)(ends >> 32) * 33u);
    // Distinguish names with the same prefix and suffix. This is
    // only a bucket hint. Longer names still compare the full middle.
    if (n > 8) {
        uint32_t mid;
        memcpy(&mid, s + (n - 4) / 2, 4);
        h ^= mid * 113u;
    }
    return (h * 2654435761u) >> (32 - KEY_BITS);
}

// Only short, unescaped ASCII names reach this function. Hash collisions
// require a full byte comparison. Replace the last candidate on a miss.
// Return a strong reference even if another call later evicts the slot.
static inline PyObject *member_name(KeyCache *cache, const Token *t, Builder *builder) {
    const char *s = builder->src + t->data;
    uint64_t ends = key_ends(s, t->size);
    unsigned first = key_slot(s, t->size, ends);
    for (unsigned probe = 0; probe < KEY_PROBES; ++probe) {
        unsigned i = (first + probe) & (KEY_COUNT - 1);
        PyObject *key = cache->entries[i].name;
        if (key != NULL) {
            if (cache->entries[i].ends == ends && PyUnicode_GET_LENGTH(key) == t->size &&
                (t->size <= 8 || memcmp(PyUnicode_1BYTE_DATA(key) + 4, s + 4, t->size - 8) == 0))
                return Py_NewRef(key);
            if (probe + 1 < KEY_PROBES) continue;
        }
        PyObject *obj = make_string(t, builder);
        if (!obj) return NULL;
        cache->entries[i].name = obj;
        cache->entries[i].ends = ends;
        Py_XDECREF(key);
        return Py_NewRef(obj);
    }
    Py_UNREACHABLE();
}

static int visit_keys(PyObject *module, visitproc visit, void *arg) {
    KeyCache *cache = PyModule_GetState(module);
    if (cache) {
        for (unsigned i = 0; i < KEY_COUNT; ++i) Py_VISIT(cache->entries[i].name);
    }
    return 0;
}

static int clear_names(PyObject *module) {
    KeyCache *cache = PyModule_GetState(module);
    if (cache) {
        for (unsigned i = 0; i < KEY_COUNT; ++i) {
            cache->entries[i].ends = 0;
            Py_CLEAR(cache->entries[i].name);
        }
    }
    return 0;
}

static void module_free(void *mod) { clear_names(mod); }

static PyObject *clear_key_cache(PyObject *module, PyObject *unused) {
    (void)unused;
    clear_names(module);
    Py_RETURN_NONE;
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

// Only byte-identical records can reach this path. Share their immutable
// leaves, but recursively copy every mutable value. The Blood parser stops
// learning and matching templates at depth 16. Deep JSON still takes the
// nonrecursive path below.
static PyObject *copy_record(PyObject *src, Template *plan) {
    if (PyList_CheckExact(src)) {
        Py_ssize_t n = PyList_GET_SIZE(src);
        PyObject *out = PyList_New(n);
        if (out == NULL) return NULL;
        for (Py_ssize_t i = 0; i < n; ++i) {
            PyObject *value = PyList_GET_ITEM(src, i);
            PyObject *item = PyList_CheckExact(value) || PyDict_CheckExact(value)
                           ? copy_record(value, NULL) : Py_NewRef(value);
            if (!item) {
                Py_DECREF(out);
                return NULL;
            }
            PyList_SET_ITEM(out, i, item);
        }
        return out;
    }
    PyObject *out = PyDict_Copy(src);
    if (out == NULL) return NULL;
    // The source dictionary is private and stays unchanged until the
    // entire result is ready. Remember iterator positions, never borrowed
    // references. Subsequent copies can skip immutable prefixes and tails.
    int learn = plan && !plan->ready;
    int bounded = plan && plan->ready;
    Py_ssize_t pos = bounded ? plan->start : 0;
    PyObject *key, *value;
    while (!bounded || pos != plan->end) {
        Py_ssize_t prev = pos;
        if (!PyDict_Next(src, &pos, &key, &value)) break;
        if (!PyList_CheckExact(value) && !PyDict_CheckExact(value)) continue;
        if (learn) {
            if (plan->end == 0) plan->start = prev;
            plan->end = pos;
        }
        PyObject *child = copy_record(value, NULL);
        if (!child || PyDict_SetItem(out, key, child) < 0) {
            Py_XDECREF(child);
            Py_DECREF(out);
            return NULL;
        }
        Py_DECREF(child);
    }
    if (learn) plan->ready = 1;
    return out;
}

#if BJ_DICT_COPY
static void clear_columns(Builder *b) {
    if (b->columns) {
#if PY_VERSION_HEX >= 0x030E0000
        PyObject_GC_Track(b->columns);
#endif
        Py_CLEAR(b->columns);
    }
}
#endif

static void clear_templates(Builder *builder) {
#if BJ_DICT_COPY
    clear_columns(builder);
#endif
    if (builder->templates) {
        for (int i = 0; i < TEMPLATE_LIMIT; ++i) Py_XDECREF(builder->templates[i].source);
        PyMem_Free(builder->templates);
    }
}

static inline PyObject *float_value(const Token *t) {
    double value;
    memcpy(&value, &t->data, sizeof(value));
    return PyFloat_FromDouble(value);
}

static PyObject *build_value(Context *, const Token *, size_t, const char *, size_t);

static PyObject *reference(const Token *t, Builder *b) {
    if (t->size < TEMPLATE_LIMIT) {
        if (b->templates && b->templates[t->size].source) {
            Template *plan = &b->templates[t->size];
            return copy_record(plan->source, plan);
        }
        // A selected subtree may refer to an object earlier in the
        // document. Rebuild that object from its already validated tokens.
        // Each nested reference is deeper and limited by RECORD_DEPTH.
        if (t->data < b->start && b->nodes[t->data].tag == BJ_TEMPLATE + t->size &&
            b->nodes[t->data].data <= b->start)
            return build_value(b->ctx, b->nodes, b->start, b->decoded, (size_t)t->data);
    }
    PyErr_SetString(PyExc_SystemError, "missing Blood record template");
    return NULL;
}

static inline __attribute__((always_inline))
PyObject *atom(const Token *t, Builder *builder) {
    static PyObject *const literals[] = {Py_None, Py_False, Py_True};
    if (t->tag == BJ_ASCII) return make_string(t, builder);
    if (t->tag == BJ_FLOAT) return float_value(t);
    if (t->tag == BJ_INT) return PyLong_FromLongLong((int64_t)t->data);
    if (t->tag <= BJ_TRUE) return Py_NewRef(literals[t->tag]);
    if (t->tag == BJ_BIG) return big_integer(builder->src, t);
    return make_string(t, builder);
}

static inline PyObject *scalar(const Token *t, Builder *builder) {
    // Empty children and whole-object references also occupy one token.
    if (t->tag == BJ_ARRAY) return PyList_New(0);
    if (t->tag == BJ_OBJECT) return PyDict_New();
    if (t->tag == BJ_REFERENCE) return reference(t, builder);
    return atom(t, builder);
}

static inline PyObject *field_name(const Token *t, Builder *b) {
    if (t->tag == BJ_ASCII && t->size <= KEY_BYTES && b->ctx->cache)
        return member_name(b->ctx->cache, t, b);
    return make_string(t, b);
}

// Nested row values contain at most ROW_LEVELS (two) ordinary containers.
// No row or template markers occur inside them. A deeper object always
// uses the general iterative builder.
static PyObject *row_container(Builder *, const Token **, const Token *);

static inline PyObject *row_value(Builder *b, const Token **cursor) {
    const Token *t = (*cursor)++;
    if (t->tag == BJ_ARRAY || t->tag == BJ_OBJECT)
        return row_container(b, cursor, t);
    return atom(t, b);
}

static PyObject *row_container(Builder *b, const Token **cursor, const Token *t) {
    if (t->tag == BJ_ARRAY) {
        PyObject *list = PyList_New(t->size);
        if (!list) return NULL;
        for (uint32_t i = 0; i < t->size; ++i) {
            PyObject *item = row_value(b, cursor);
            if (!item) {
                Py_DECREF(list);
                return NULL;
            }
            PyList_SET_ITEM(list, i, item);
        }
        return list;
    }
    PyObject *dict = PyDict_New();
    if (!dict) return NULL;
    for (uint32_t i = 0; i < t->size; ++i) {
        PyObject *key = field_name((*cursor)++, b);
        PyObject *item = key ? row_value(b, cursor) : NULL;
        int rc = item ? PyDict_SetItem(dict, key, item) : -1;
        Py_XDECREF(key);
        Py_XDECREF(item);
        if (rc < 0) {
            Py_DECREF(dict);
            return NULL;
        }
    }
    return dict;
}

#if BJ_DICT_COPY
// Compare only immutable leaves. Compare floats by bits (including
// negative zero). Big integers must go through CPython's digit check.
static inline int same_scalar(const Builder *b, const Token *a, const Token *v) {
    if (a->tag != v->tag) return 0;
    if (a->tag == BJ_FLOAT || (a->tag == BJ_INT && a->data > 256))
        return a->data == v->data;
    if ((a->tag == BJ_ASCII || a->tag == BJ_STRING) && a->size > 1 && a->size == v->size)
        return memcmp(b->src + a->data, b->src + v->data, a->size) == 0;
    return 0;
}

// Sample a few adjacent scalar rows once per layout. This is a hint
// about which columns are worth comparing, never evidence for a hit.
static uint64_t constant_fields(const Builder *b, const Token *t, uint32_t n) {
    enum { SAMPLE = 4 };
    if (t->tag != BJ_ROW || n > 64) return 0;
    size_t stride = 2 * n + 1;
    if ((size_t)(b->limit - t) < SAMPLE * stride) return 0;
    for (size_t j = 1; j < SAMPLE; ++j) {
        const Token *row = t + stride * j;
        if (row->tag != BJ_ROW || row->size != n || row[1].data != t[1].data) return 0;
    }
    uint64_t mask = 0;
    for (uint32_t i = 0; i < n; ++i) {
        const Token *cell = t + 2 + 2 * i;
        size_t j = 1;
        while (j < SAMPLE && same_scalar(b, cell, cell + stride * j)) ++j;
        if (j == SAMPLE) mask |= UINT64_C(1) << i;
    }
    return mask;
}

// Each run copies its key tokens from one fully parsed sibling. Its
// first key's source offset identifies that run, even after a layout
// change. Keep one private dict of names and immutable leaves per builder.
static int prepare_columns(Builder *b, const Token *p, uint32_t n) {
    if (p->data == b->first_key) return 0;
    b->first_key = p->data;
    clear_columns(b);
    b->anchor = NULL;
    b->stable = b->changed = 0;
    const Token *first = p - 1;
    PyObject *dict = PyDict_New();
    if (!dict) return -1;
    for (uint32_t i = 0; i < n; ++i) {
        PyObject *key = field_name(p++, b);
        int rc = key ? PyDict_SetItem(dict, key, Py_None) : -1;
        Py_XDECREF(key);
        if (rc < 0) {
            Py_DECREF(dict);
            return -1;
        }
        p = p->tag == BJ_ARRAY || p->tag == BJ_OBJECT ? b->nodes + p->data : p + 1;
    }
    // Duplicate names require normal insertion in source order. In
    // particular, still convert every value that will be overwritten.
    if (PyDict_GET_SIZE(dict) == n) {
        // CPython 3.14+ tracks even dictionaries containing only atomic
        // values. This private prototype has no cycles and is invisible
        // to gc.get_objects() during allocations in a nested row.
#if PY_VERSION_HEX >= 0x030E0000
        PyObject_GC_UnTrack(dict);
#endif
        b->columns = dict;
        b->stable = constant_fields(b, first, n);
    } else {
        Py_DECREF(dict);
    }
    return 0;
}

// A copied dictionary already owns its references. Keep an inherited
// scalar only after checking it against the last scalar row. A nested
// row always builds all of its values and never updates this prototype.
static inline int fill_columns(Builder *b, const Token *p, size_t n, PyDictUnicodeEntry *entries) {
    const Token *prev = b->anchor;
    uint64_t different = 0;
    for (size_t j = 0; j < n; ++j) {
        const Token *cell = p + 2 * j + 1;
        uint64_t bit = b->stable & (UINT64_C(1) << j);
        if (bit && prev && same_scalar(b, prev + 2 * j + 1, cell)) continue;
        PyObject *item = atom(cell, b);
        if (!item) return -1;
        Py_SETREF(entries[j].me_value, item);
        if (bit) {
            different |= bit;
            if (PyDict_SetItem(b->columns, entries[j].me_key, item) < 0) return -1;
        }
    }
    // Stop checking a column after two consecutive changes.
    b->stable &= ~(b->changed & different);
    b->changed = different;
    b->anchor = p;
    return 0;
}
#endif

static __attribute__((noinline)) PyObject *build_row(Builder *b, const Token *t) {
    const Token *p = t + 1;
#if BJ_DICT_COPY
    if (prepare_columns(b, p, t->size) < 0) return NULL;
    if (b->columns) {
        PyObject *out = PyDict_Copy(b->columns);
        if (!out) return NULL;
        PyDictObject *m = (PyDictObject *)out;
        PyDictKeysObject *keys = m->ma_keys;
        // Only replace owned value references in a new, unpublished
        // copy with private storage. Leave every hash, key,
        // index, insertion position and version assigned by CPython intact.
        if (!m->ma_values && keys->dk_kind == DICT_KEYS_UNICODE && keys->dk_refcnt == 1 &&
            keys->dk_nentries == t->size && m->ma_used == t->size && Py_REFCNT(out) == 1) {
            int tracked = PY_VERSION_HEX >= 0x030E0000;
#ifdef _PyObject_GC_IS_TRACKED
            tracked |= _PyObject_GC_IS_TRACKED(out);
#else
            tracked |= PyObject_GC_IsTracked(out);
#endif
            if (tracked) PyObject_GC_UnTrack(out);
            PyDictUnicodeEntry *entries = DK_UNICODE_ENTRIES(keys);
            if (t->tag == BJ_ROW && b->stable) {
                if (fill_columns(b, p, t->size, entries) < 0) goto fail;
            } else if (t->tag == BJ_ROW) {
                for (size_t i = 0; i < t->size; ++i) {
                    PyObject *item = atom(p + 2 * i + 1, b);
                    if (!item) goto fail;
                    Py_SETREF(entries[i].me_value, item);
                }
            } else {
                for (uint32_t i = 0; i < t->size; ++i) {
                    ++p;  // skip the verified key
                    PyObject *item = row_value(b, &p);
                    if (!item) goto fail;
                    Py_SETREF(entries[i].me_value, item);
                }
            }
            // Older interpreters leave scalar-only dictionaries untracked.
            if (tracked || t->tag == BJ_NESTED_ROW) PyObject_GC_Track(out);
            return out;
fail:
            if (tracked) PyObject_GC_Track(out);
            Py_DECREF(out);
            return NULL;
        }
        Py_DECREF(out);
    }
#endif
    return row_container(b, &p, t);
}

// Each active frame owns one unfinished container. Attach it to its parent
// only when complete. No borrowed Python references survive a callback.
typedef struct {
    PyObject *container;
    const Token *key;  // NULL for lists
    uint32_t used, count;
} Frame;

static PyObject *build_value(Context *ctx, const Token *nodes, size_t count,
                             const char *text, size_t start) {
    Builder builder = {.src = ctx->src, .decoded = text, .original = ctx->unicode_input,
                       .ctx = ctx, .nodes = nodes, .start = start};
#if BJ_DICT_COPY
    builder.limit = nodes + count;
#endif
    const Token *p = nodes + start;
    Frame local[32];
    Frame *stack = local;
    size_t depth = 0, capacity = 32;
    PyObject *value = NULL;

    while (p < nodes + count) {
        const Token *t = p++;
        if (t->tag == BJ_ROW || t->tag == BJ_NESTED_ROW) {
            value = build_row(&builder, t);
            if (!value) goto fail;
            p = nodes + t->data;
        } else if (t->tag == BJ_ARRAY || t->tag == BJ_OBJECT || t->tag >= BJ_TEMPLATE) {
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
            if (t->tag >= BJ_TEMPLATE) {
                // The template must survive even if a duplicate key later
                // discards the subtree containing its first occurrence.
                if (t->tag - BJ_TEMPLATE >= TEMPLATE_LIMIT) {
                    Py_DECREF(value);
                    PyErr_SetString(PyExc_SystemError, "invalid Blood record slot");
                    goto fail;
                }
                if (!builder.templates) {
                    builder.templates = PyMem_Calloc(TEMPLATE_LIMIT, sizeof(Template));
                    if (!builder.templates) {
                        Py_DECREF(value);
                        PyErr_NoMemory();
                        goto fail;
                    }
                }
                builder.templates[t->tag - BJ_TEMPLATE].source = Py_NewRef(value);
            }
            // Skip scalar dispatch for a pair of floats. Other arrays
            // with one token per element can also bypass the frame stack.
            if (t->tag == BJ_ARRAY && t->size == 2 &&
                p[0].tag == BJ_FLOAT && p[1].tag == BJ_FLOAT) {
                PyObject *x = float_value(p);
                PyObject *y = x ? float_value(p + 1) : NULL;
                if (y == NULL) {
                    Py_XDECREF(x);
                    Py_DECREF(value);
                    goto fail;
                }
                PyList_SET_ITEM(value, 0, x);
                PyList_SET_ITEM(value, 1, y);
                p += 2;
            } else if (t->tag == BJ_ARRAY && t->data == (size_t)(p - nodes) + t->size) {
                for (uint32_t i = 0; i < t->size; ++i) {
                    PyObject *item = scalar(p++, &builder);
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
                const Token *key = t->tag != BJ_ARRAY ? p++ : NULL;
                stack[depth++] = (Frame){value, key, 0, t->size};
                continue;
            }
        } else {
            value = scalar(t, &builder);
            if (value == NULL) goto fail;
        }

        for (;;) {
            if (depth == 0) {
                if (stack != local) PyMem_Free(stack);
                clear_templates(&builder);
                return value;
            }
            Frame *parent = &stack[depth - 1];
            if (parent->key == NULL) {
                PyList_SET_ITEM(parent->container, parent->used, value);
            } else {
                // Large objects often have one-off names that churn through the memo.
                PyObject *key = parent->count <= KEY_COUNT / 2
                              ? field_name(parent->key, &builder) : make_string(parent->key, &builder);
                int rc = key ? PyDict_SetItem(parent->container, key, value) : -1;
                Py_XDECREF(key);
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
    clear_templates(&builder);
    while (depth != 0) Py_DECREF(stack[--depth].container);
    if (stack != local) PyMem_Free(stack);
    return NULL;
}

// Python can reject valid decimal integers over its configured digit
// limit. Apply that policy to unselected values and missing paths too.
// The selected range goes through the same converter in build_value.
static int check_skipped(const char *src, const Token *nodes, size_t count, size_t start) {
    for (size_t i = 0; i < count; ++i) {
        const Token *t = nodes + i;
        if (i == start) {
            if (t->tag == BJ_ARRAY || t->tag == BJ_OBJECT || t->tag >= BJ_ROW)
                i = (size_t)t->data - 1;
        } else if (t->tag == BJ_BIG) {
            PyObject *number = big_integer(src, t);
            if (!number) return -1;
            Py_DECREF(number);
        }
    }
    return 0;
}

int32_t bj_build(uint64_t handle, const Token *nodes, size_t count,
                 const uint8_t *text, size_t text_len, uint64_t start, uint8_t wide) {
    (void)text_len;
    Context *ctx = (Context *)(uintptr_t)handle;
    if (start != 0) {
        if (wide && check_skipped(ctx->src, nodes, count, (size_t)start) < 0) return -1;
        if (start >= count) {
            PyErr_SetString(PyExc_LookupError, "JSON path not found");
            return -1;
        }
    }
    ctx->result = build_value(ctx, nodes, count, (const char *)text, (size_t)start);
    return ctx->result ? 1 : -1;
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

static PyObject *decode(PyObject *module, PyObject *obj, const char *path, size_t path_len) {
    Context ctx = {.cache = PyModule_GetState(module)};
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
    int32_t rc = bj_parse((uintptr_t)&ctx, (const uint8_t *)ctx.src, (size_t)ctx.len,
                          ctx.unicode_input != NULL, (const uint8_t *)path, path_len);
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

static PyObject *loads(PyObject *module, PyObject *obj) {
    return decode(module, obj, "", 0);
}

static PyObject *extract(PyObject *module, PyObject *args) {
    PyObject *data, *path;
    if (!PyArg_ParseTuple(args, "OS:_extract", &data, &path)) return NULL;
    return decode(module, data, PyBytes_AS_STRING(path), (size_t)PyBytes_GET_SIZE(path));
}

static PyMethodDef methods[] = {
    {"_extract", extract, METH_VARARGS, NULL},
    {"loads", loads, METH_O, "loads(data, /)\n--\n\nDecode JSON from str or a UTF-8 buffer."},
    {"clear_key_cache", clear_key_cache, METH_NOARGS,
     "clear_key_cache()\n--\n\nRelease cached ASCII object names in this interpreter."},
    {NULL, NULL, 0, NULL}
};

static struct PyModuleDef module = {
    PyModuleDef_HEAD_INIT,
    .m_name = "bloodjson._native",
    .m_size = sizeof(KeyCache),
    .m_traverse = visit_keys,
    .m_clear = clear_names,
    .m_free = module_free,
    .m_methods = methods,
};

PyMODINIT_FUNC PyInit__native(void) { return PyModule_Create(&module); }
