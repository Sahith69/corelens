#include <stdio.h>
#include <stdlib.h>

struct Node {
    int val;
    struct Node *L;
    struct Node *R;
};

struct Node* create_node(int val) {
    struct Node *n = (struct Node *)malloc(sizeof(struct Node));
    n->val = val;
    n->L = NULL;
    n->R = NULL;
    return n;
}

struct Node* insert(struct Node *root, int val) {
    if (root == NULL) return create_node(val);
    if (val < root->val)
        root->L = insert(root->L, val);
    else if (val > root->val)
        root->R = insert(root->R, val);
    return root;
}

int main(void) {
    struct Node *root = NULL;
    root = insert(root, 20);
    root = insert(root, 10);
    root = insert(root, 30);
    printf("Inserted 20, 10, 30\n");
    return 0;
}
