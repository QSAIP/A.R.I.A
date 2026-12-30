/* Test double for the TinyASR v10 C ABI. No speech inference. */
#include <stdint.h>
#include <stddef.h>
#include <stdlib.h>
#include <string.h>
uint32_t tinyasr_version(void) { return 10; }
void *tinyasr_load_file(const char *a, const char *b, char *e, size_t n) {
    const char *expected = getenv("ARIA_TEST_EXPECT_MODEL");
    if (expected && strcmp(a, expected) != 0) {
        if (n) { strncpy(e, "wrong model selected", n - 1); e[n - 1] = 0; }
        return NULL;
    }
    (void)b; return malloc(1);
}
void tinyasr_free(void *p) { free(p); }
void tinyasr_set_threads(void *p, uint32_t n) { (void)p; (void)n; }
void *tinyasr_file_new(void *m, const char *l, uint32_t b, char *e, size_t n) {
    (void)m; (void)l; (void)b; (void)e; (void)n; return calloc(1, sizeof(int));
}
void tinyasr_file_push(void *p, const float *s, size_t n) { (void)p; (void)s; (void)n; }
void tinyasr_file_finish(void *p) { (void)p; }
const char *tinyasr_file_next(void *p) {
    int *i = p;
    return (*i)++ == 0 ? "[{\"text\":\"Hello\",\"start\":0,\"end\":0.5},{\"text\":\"!\",\"start\":0.5,\"end\":0.6,\"join\":true}]" : NULL;
}
void tinyasr_file_free(void *p) { free(p); }
void *tinyasr_session_new(void *m, const char *l, void *clock, uint32_t b, int low, char *e, size_t n) {
    (void)m; (void)l; (void)clock; (void)b; (void)low; (void)e; (void)n; return malloc(1);
}
const char *tinyasr_session_push(void *p, const float *s, size_t n) {
    (void)p; (void)s; (void)n;
    return "[{\"type\":\"partial\",\"open\":[],\"tail\":[{\"text\":\"Hello\",\"start\":0,\"end\":0.5}]}]";
}
const char *tinyasr_session_finish(void *p) {
    (void)p; return "[{\"type\":\"commit\",\"words\":[{\"text\":\"Hello\",\"start\":0,\"end\":0.5}]}]";
}
void tinyasr_session_free(void *p) { free(p); }
