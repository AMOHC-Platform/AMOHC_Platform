C     Legacy Fortran 77 Lorenz ODE RK4 Integrator
C     Demonstrates PARAMETER, DATA arrays, COMMON, and GOTO divergence exit
      SUBROUTINE LORENZ_RHS(Y, DYDT)
      IMPLICIT NONE
      DOUBLE PRECISION Y(3), DYDT(3)
      DOUBLE PRECISION SIGMA, RHO, BETA
      COMMON /LORENZ_P/ SIGMA, RHO, BETA

      DYDT(1) = SIGMA * (Y(2) - Y(1))
      DYDT(2) = Y(1) * (RHO - Y(3)) - Y(2)
      DYDT(3) = Y(1) * Y(2) - BETA * Y(3)
      RETURN
      END

      SUBROUTINE LORENZ_RK4(NSTEPS, DT, Y0, TRAJ, DIVERGED)
      IMPLICIT NONE
      INTEGER NDIM
      PARAMETER (NDIM = 3)
      INTEGER NSTEPS, STEP, I, DIVERGED
      DOUBLE PRECISION DT, Y0(NDIM), TRAJ(NDIM, NSTEPS + 1)
      DOUBLE PRECISION Y(NDIM), K1(NDIM), K2(NDIM), K3(NDIM), K4(NDIM)
      DOUBLE PRECISION YTMP(NDIM), NORM2
      DOUBLE PRECISION W_RK(4)
      DATA W_RK /1.0D0, 2.0D0, 2.0D0, 1.0D0/

      DIVERGED = 0
      DO 10 I = 1, NDIM
         Y(I) = Y0(I)
         TRAJ(I, 1) = Y(I)
   10 CONTINUE

      DO 100 STEP = 1, NSTEPS
         CALL LORENZ_RHS(Y, K1)
         DO 20 I = 1, NDIM
            YTMP(I) = Y(I) + 0.5D0 * DT * K1(I)
   20    CONTINUE
         CALL LORENZ_RHS(YTMP, K2)
         DO 30 I = 1, NDIM
            YTMP(I) = Y(I) + 0.5D0 * DT * K2(I)
   30    CONTINUE
         CALL LORENZ_RHS(YTMP, K3)
         DO 40 I = 1, NDIM
            YTMP(I) = Y(I) + DT * K3(I)
   40    CONTINUE
         CALL LORENZ_RHS(YTMP, K4)

         NORM2 = 0.0D0
         DO 50 I = 1, NDIM
            Y(I) = Y(I) + (DT / 6.0D0) * (W_RK(1) * K1(I)
     &           + W_RK(2) * K2(I) + W_RK(3) * K3(I) + W_RK(4) * K4(I))
            TRAJ(I, STEP + 1) = Y(I)
            NORM2 = NORM2 + Y(I) * Y(I)
   50    CONTINUE

         IF (NORM2 .GT. 1.0D12) GOTO 900
  100 CONTINUE
      RETURN

  900 DIVERGED = 1
      RETURN
      END
