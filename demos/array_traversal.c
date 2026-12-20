#include <stdio.h>

int main(void) {
    int arr[3] = {10, 20, 30};
    int sum = 0;

    for (int i = 0; i < 3; i++) {
        sum = sum + arr[i];
    }

    printf("Sum = %d\n", sum);
    return 0;
}
