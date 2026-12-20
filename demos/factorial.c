#include <stdio.h>

int factorial(int n) {
    if (n == 1) return 1;
    return n * factorial(n - 1);
}

int main(void) {
    int ans = factorial(3);
    printf("Answer = %d\n", ans);
    return 0;
}
