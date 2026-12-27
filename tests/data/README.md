# Test data

[JSONTestSuite](https://github.com/nst/JSONTestSuite/tree/1ef36fa01286573e846ac449e8683f8833c5b26a/test_parsing)
by Nicolas Seriot, revision `1ef36fa01286573e846ac449e8683f8833c5b26a`. The ZIP contains
the 318 files in `test_parsing`, stored byte-for-byte at its root, including invalid
UTF-8. See [the included MIT license](LICENSE-JSONTestSuite.txt). The test and report
read the ZIP directly without extraction or network access.

Files starting with `y_` must be accepted and `n_` must be rejected. The suite
explicitly allows either result for `i_` files. We list those separately.
