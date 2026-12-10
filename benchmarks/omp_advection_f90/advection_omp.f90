! Free-form Fortran 90 Batched Upwind Advection-Reaction Kernel
! Demonstrates OpenMP PARALLEL DO, INTENT specifiers, MERGE, and EXP
MODULE advection_mod
  IMPLICIT NONE
CONTAINS

  SUBROUTINE batch_advect_react(nbatch, nx, dt, dx, vel, decay, u_in, u_out)
    INTEGER, INTENT(IN) :: nbatch, nx
    REAL(8), INTENT(IN) :: dt, dx, vel(nbatch), decay
    REAL(8), INTENT(IN) :: u_in(nbatch, nx)
    REAL(8), INTENT(OUT) :: u_out(nbatch, nx)

    INTEGER :: b, i
    REAL(8) :: cfl, left_val, right_val, adv_term, react_factor

    react_factor = EXP(-decay * dt)

!$OMP PARALLEL DO DEFAULT(SHARED) PRIVATE(b, i, cfl, left_val, right_val, adv_term)
    DO b = 1, nbatch
      cfl = vel(b) * dt / dx
      DO i = 1, nx
        left_val = MERGE(u_in(b, nx), u_in(b, i - 1), i == 1)
        right_val = MERGE(u_in(b, 1), u_in(b, i + 1), i == nx)
        IF (vel(b) >= 0.0D0) THEN
          adv_term = u_in(b, i) - cfl * (u_in(b, i) - left_val)
        ELSE
          adv_term = u_in(b, i) - cfl * (right_val - u_in(b, i))
        END IF
        u_out(b, i) = MAX(0.0D0, adv_term * react_factor)
      END DO
    END DO
!$OMP END PARALLEL DO

  END SUBROUTINE batch_advect_react

END MODULE advection_mod
