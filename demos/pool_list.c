#include <stdio.h>

struct Node {
    int data;
    struct Node *next;
};

int main(void) {
    struct Node pool[3];

    pool[0].data = 10; pool[0].next = &pool[1];
    pool[1].data = 20; pool[1].next = &pool[2];
    pool[2].data = 30; pool[2].next = NULL;

    printf("%d -> %d -> %d -> NULL\n", pool[0].data, pool[1].data, pool[2].data);
    return 0;
}
