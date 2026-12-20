#include <stdio.h>
#include <stdlib.h>

#define N 128

typedef struct Node {
    int value;
    struct Node *next;
} Node;

int main(void) {
    /* Contiguous pool allocation keeps linked nodes adjacent in memory */
    Node *pool = (Node *)malloc(N * sizeof(Node));
    if (!pool) return 1;

    for (int i = 0; i < N; i++) {
        pool[i].value = i * 2;
        pool[i].next = (i < N - 1) ? &pool[i + 1] : NULL;
    }

    long sum = 0;
    Node *curr = &pool[0];
    while (curr != NULL) {
        sum += curr->value;
        curr = curr->next;
    }

    printf("Pool list sum = %ld\n", sum);
    free(pool);
    return 0;
}
