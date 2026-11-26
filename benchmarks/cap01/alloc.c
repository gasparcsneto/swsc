/*
 * glibc-only, process-wide instrumentation for the isolated benchmark.
 * Counts requested byte traffic, including each realloc request, not live bytes.
 * No I/O in hooks. This benchmark is single-threaded, but atomics also cover
 * allocations made by any library threads.
 */
#include <inttypes.h>
#include <stdatomic.h>
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <unistd.h>

extern void *__libc_malloc(size_t);
extern void *__libc_calloc(size_t, size_t);
extern void *__libc_realloc(void *, size_t);
extern void __libc_free(void *);

static _Atomic uint64_t malloc_calls, calloc_calls, realloc_calls, free_calls;
static _Atomic uint64_t requested_bytes;

#define ADD(counter, n) atomic_fetch_add_explicit(&(counter), (n), memory_order_relaxed)

void *malloc(size_t size) {
    ADD(malloc_calls, 1);
    ADD(requested_bytes, size);
    return __libc_malloc(size);
}

void *calloc(size_t n, size_t size) {
    ADD(calloc_calls, 1);
    if (size == 0 || n <= SIZE_MAX / size) {
        ADD(requested_bytes, n * size);
    }
    return __libc_calloc(n, size);
}

void *realloc(void *ptr, size_t size) {
    ADD(realloc_calls, 1);
    ADD(requested_bytes, size);
    return __libc_realloc(ptr, size);
}

void free(void *ptr) {
    if (ptr != NULL) {
        ADD(free_calls, 1);
    }
    __libc_free(ptr);
}

__attribute__((destructor)) static void emit_counters(void) {
    char buf[256];
    int len = snprintf(buf, sizeof(buf),
        "alloc_intercept malloc=%" PRIu64 " calloc=%" PRIu64
        " realloc=%" PRIu64 " free_nonnull=%" PRIu64
        " requested_bytes=%" PRIu64 "\n",
        (uint64_t)malloc_calls, (uint64_t)calloc_calls, (uint64_t)realloc_calls,
        (uint64_t)free_calls, (uint64_t)requested_bytes);
    if (len > 0 && (size_t)len < sizeof(buf)) {
        (void)write(STDERR_FILENO, buf, (size_t)len);
    }
}
