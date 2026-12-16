/*
 * heat1d.c - 1D Heat Diffusion Example (MIT License)
 *
 * Simulates heat diffusing along a 1D rod with fixed zero-temperature ends
 * using an explicit finite-difference scheme:
 *     u_next[i] = u[i] + r * (u[i - 1] - 2.0 * u[i] + u[i + 1])
 *
 * Two core routines for AMOHC porting exercises:
 *   1. step_heat       - advance the temperature grid by one time step
 *   2. compute_l2_norm - compute the Euclidean (L2) norm of the grid
 */

#include <math.h>
#include <stdio.h>
#include <stdlib.h>

#define GRID_POINTS 501
#define TIME_STEPS 5000
#define DIFFUSION_R 0.25
#define REPORT_EVERY 1000
#define PI_VAL 3.14159265358979323846

/*
 * Advance the 1D temperature grid by one explicit Euler time step.
 * Endpoints i = 0 and i = n - 1 are held fixed at 0.0 (Dirichlet BCs).
 */
void step_heat(const double *u, double *u_next, int n, double r) {
    u_next[0] = 0.0;
    for (int i = 1; i < n - 1; ++i) {
        u_next[i] = u[i] + r * (u[i - 1] - 2.0 * u[i] + u[i + 1]);
    }
    u_next[n - 1] = 0.0;
}

/*
 * Compute the Euclidean (L2) norm sqrt(sum_i u[i]^2) of the temperature grid.
 */
double compute_l2_norm(const double *u, int n) {
    double sum_sq = 0.0;
    for (int i = 0; i < n; ++i) {
        sum_sq += u[i] * u[i];
    }
    return sqrt(sum_sq);
}

int main(void) {
    double *u = (double *)malloc((size_t)GRID_POINTS * sizeof(double));
    double *u_next = (double *)malloc((size_t)GRID_POINTS * sizeof(double));
    if (u == NULL || u_next == NULL) {
        fprintf(stderr, "Error: failed to allocate grid arrays.\n");
        free(u);
        free(u_next);
        return 1;
    }

    for (int i = 0; i < GRID_POINTS; ++i) {
        double x = (double)i / (double)(GRID_POINTS - 1);
        u[i] = sin(PI_VAL * x);
    }
    u[0] = 0.0;
    u[GRID_POINTS - 1] = 0.0;

    int mid_idx = GRID_POINTS / 2;
    printf("step=0 l2_norm=%.12f mid=%.12f\n",
           compute_l2_norm(u, GRID_POINTS), u[mid_idx]);

    for (int step = 1; step <= TIME_STEPS; ++step) {
        step_heat(u, u_next, GRID_POINTS, DIFFUSION_R);
        double *tmp = u;
        u = u_next;
        u_next = tmp;

        if (step % REPORT_EVERY == 0) {
            printf("step=%d l2_norm=%.12f mid=%.12f\n",
                   step, compute_l2_norm(u, GRID_POINTS), u[mid_idx]);
        }
    }

    free(u);
    free(u_next);
    return 0;
}
