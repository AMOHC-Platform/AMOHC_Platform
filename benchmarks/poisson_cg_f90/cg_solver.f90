! Free-form Fortran 90 Conjugate Gradient Solver for 1D Poisson System
! Demonstrates MODULE/CONTAINS, DO WHILE convergence loop, DOT_PRODUCT
MODULE poisson_cg_mod
  IMPLICIT NONE
CONTAINS

  SUBROUTINE apply_laplacian_1d(n, x, ax)
    INTEGER, INTENT(IN) :: n
    REAL(8), INTENT(IN) :: x(n)
    REAL(8), INTENT(OUT) :: ax(n)
    INTEGER :: i

    DO i = 1, n
      IF (i == 1) THEN
        ax(i) = 2.0D0 * x(i) - x(i + 1)
      ELSE IF (i == n) THEN
        ax(i) = -x(i - 1) + 2.0D0 * x(i)
      ELSE
        ax(i) = -x(i - 1) + 2.0D0 * x(i) - x(i + 1)
      END IF
    END DO
  END SUBROUTINE apply_laplacian_1d

  SUBROUTINE solve_cg_1d(n, b, tol, max_iter, x, iter_used, final_res)
    INTEGER, INTENT(IN) :: n, max_iter
    REAL(8), INTENT(IN) :: b(n), tol
    REAL(8), INTENT(INOUT) :: x(n)
    INTEGER, INTENT(OUT) :: iter_used
    REAL(8), INTENT(OUT) :: final_res

    REAL(8) :: r(n), p(n), ap(n)
    REAL(8) :: rsold, rsnew, alpha, beta, denom, tol_sq

    CALL apply_laplacian_1d(n, x, ap)
    r = b - ap
    p = r
    rsold = DOT_PRODUCT(r, r)
    tol_sq = tol * tol
    iter_used = 0

    DO WHILE (rsold > tol_sq .AND. iter_used < max_iter)
      CALL apply_laplacian_1d(n, p, ap)
      denom = DOT_PRODUCT(p, ap)
      IF (denom <= 1.0D-30) EXIT
      alpha = rsold / denom
      x = x + alpha * p
      r = r - alpha * ap
      rsnew = DOT_PRODUCT(r, r)
      beta = rsnew / rsold
      p = r + beta * p
      rsold = rsnew
      iter_used = iter_used + 1
    END DO

    final_res = SQRT(rsold)
  END SUBROUTINE solve_cg_1d

END MODULE poisson_cg_mod
