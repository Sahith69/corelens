#include <stdio.h>

struct Node {
    int val;
    struct Node *left;
    struct Node *right;
};

int main(void) {
    struct Node left  = {10, NULL, NULL};
    struct Node right = {30, NULL, NULL};
    struct Node root  = {20, &left, &right};

    printf("Root = %d\n", root.val);
    printf("Left = %d, Right = %d\n", root.left->val, root.right->val);
    return 0;
}
