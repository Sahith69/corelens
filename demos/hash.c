#include <stdio.h>
#include <stdlib.h>

#define SIZE 3

struct Node {
    char *key;
    int value;
    struct Node *next;
};

struct Node *buckets[SIZE];

int hash(const char *key) {
    return ((unsigned char)key[0] + (unsigned char)key[1] + 2) % SIZE;
}

void insert(char *key, int val) {
    int idx = hash(key);
    struct Node *new_node = (struct Node *)malloc(sizeof(struct Node));
    new_node->key = key;
    new_node->value = val;
    new_node->next = buckets[idx];
    buckets[idx] = new_node;
}

int main(void) {
    insert("cat", 101);
    insert("dog", 102);
    insert("ant", 103);
    printf("Inserted cat(101), dog(102), ant(103)\n");
    return 0;
}
