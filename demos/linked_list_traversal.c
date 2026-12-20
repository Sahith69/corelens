#include <stdio.h>
#include <stdlib.h>

#define N 128

typedef struct Node {
    int value;
    char pad[60];
    struct Node *next;
} Node;

int main(void) {
    Node **nodes = (Node **)malloc(N * sizeof(Node *));
    if (!nodes) return 1;

    for (int i = 0; i < N; i++) {
        nodes[i] = (Node *)malloc(sizeof(Node));
        nodes[i]->value = i * 2;
        nodes[i]->next = NULL;
    }

    /* Shuffle indices so node->next jumps across scattered heap pages */
    unsigned int seed = 42;
    for (int i = N - 1; i > 0; i--) {
        seed = seed * 1103515245 + 12345;
        int j = (seed >> 16) % (i + 1);
        Node *tmp = nodes[i];
        nodes[i] = nodes[j];
        nodes[j] = tmp;
    }

    for (int i = 0; i < N - 1; i++) {
        nodes[i]->next = nodes[i + 1];
    }

    long sum = 0;
    Node *curr = nodes[0];
    while (curr != NULL) {
        sum += curr->value;
        curr = curr->next;
    }

    printf("Linked list sum = %ld\n", sum);
    for (int i = 0; i < N; i++) {
        free(nodes[i]);
    }
    free(nodes);
    return 0;
}
