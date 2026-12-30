#ifndef ARIA_H
#define ARIA_H
#ifdef __cplusplus
extern "C" {
#endif
typedef struct AriaHandle AriaHandle;
/* Handles own their worker. Destroy only after all calls have returned. */
AriaHandle *aria_create(void);
AriaHandle *aria_create_with_worker(const char *worker_path);
/* UTF-8 JSON request and response. Response is owned by caller. */
char *aria_call(AriaHandle *handle, const char *request);
void aria_string_free(char *response);
void aria_destroy(AriaHandle *handle);
#ifdef __cplusplus
}
#endif
#endif
