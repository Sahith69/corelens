#include <stdio.h>

struct Node {
    int key;
    struct Node *next;
};

int main(void) {
    struct Node *table[3] = {NULL, NULL, NULL};

    struct Node a = {10, NULL};
    struct Node b = {13, &a}; // same bucket as 10

    table[1] = &b; // 13 -> 10

    printf("Bucket 1: %d -> %d\n", table[1]->key, table[1]->next->key);
    return 0;
}
