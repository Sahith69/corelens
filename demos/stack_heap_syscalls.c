#include <stdio.h>
#include <stdlib.h>

int global_counter = 10;

int main(void) {
    int stack_val = 42;
    int *heap_buf = (int *)malloc(16 * sizeof(int));
    if (!heap_buf) return 1;

    for (int i = 0; i < 16; i++) {
        heap_buf[i] = stack_val + global_counter + i;
    }

    printf("stack=%d global=%d heap[0]=%d\n", stack_val, global_counter, heap_buf[0]);
    free(heap_buf);
    return 0;
}
