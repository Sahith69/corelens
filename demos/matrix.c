#include <stdio.h>

int main(void) {
    int grid[2][2] = {
        {1, 2},
        {3, 4}
    };

    printf("%d %d %d %d\n", grid[0][0], grid[0][1], grid[1][0], grid[1][1]);
    return 0;
}
