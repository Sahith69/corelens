#include <stdio.h>
#include <stdlib.h>

#define N 128

int main(void) {
    int *arr = (int *)malloc(N * sizeof(int));
    if (!arr) return 1;

    for (int i = 0; i < N; i++) {
        arr[i] = i * 2;
    }

    long sum = 0;
    for (int i = 0; i < N; i++) {
        sum += arr[i];
    }

    printf("Array sum = %ld\n", sum);
    free(arr);
    return 0;
}
