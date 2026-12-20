#include <stdio.h>
#include <stdlib.h>

#define ROWS 64
#define COLS 64

int main(void) {
    int *mat = (int *)malloc(ROWS * COLS * sizeof(int));
    if (!mat) return 1;

    for (int r = 0; r < ROWS; r++) {
        for (int c = 0; c < COLS; c++) {
            mat[r * COLS + c] = r + c;
        }
    }

    /* Column-major traversal: strides by COLS * 4 bytes each step */
    long col_sum = 0;
    for (int c = 0; c < COLS; c++) {
        for (int r = 0; r < ROWS; r++) {
            col_sum += mat[r * COLS + c];
        }
    }

    /* Row-major traversal: sequential within each cache line */
    long row_sum = 0;
    for (int r = 0; r < ROWS; r++) {
        for (int c = 0; c < COLS; c++) {
            row_sum += mat[r * COLS + c];
        }
    }

    printf("Row sum = %ld, Col sum = %ld\n", row_sum, col_sum);
    free(mat);
    return 0;
}
