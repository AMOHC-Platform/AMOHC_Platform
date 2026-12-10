C     Legacy Fortran 77 Velocity-Verlet N-Body Gravitational Integrator
C     Demonstrates column-major 3xN arrays, pairwise loops, and time stepping
      SUBROUTINE COMPUTE_FORCES(N, MASS, POS, EPS2, ACC, PE)
      IMPLICIT NONE
      INTEGER N, I, J
      DOUBLE PRECISION MASS(N), POS(3, N), ACC(3, N), EPS2, PE
      DOUBLE PRECISION DX, DY, DZ, R2, INVR3, FIJ

      PE = 0.0D0
      DO 10 I = 1, N
         ACC(1, I) = 0.0D0
         ACC(2, I) = 0.0D0
         ACC(3, I) = 0.0D0
   10 CONTINUE

      DO 30 I = 1, N - 1
         DO 20 J = I + 1, N
            DX = POS(1, J) - POS(1, I)
            DY = POS(2, J) - POS(2, I)
            DZ = POS(3, J) - POS(3, I)
            R2 = DX * DX + DY * DY + DZ * DZ + EPS2
            INVR3 = 1.0D0 / (R2 * DSQRT(R2))
            FIJ = MASS(I) * MASS(J) * INVR3
            ACC(1, I) = ACC(1, I) + MASS(J) * INVR3 * DX
            ACC(2, I) = ACC(2, I) + MASS(J) * INVR3 * DY
            ACC(3, I) = ACC(3, I) + MASS(J) * INVR3 * DZ
            ACC(1, J) = ACC(1, J) - MASS(I) * INVR3 * DX
            ACC(2, J) = ACC(2, J) - MASS(I) * INVR3 * DY
            ACC(3, J) = ACC(3, J) - MASS(I) * INVR3 * DZ
            PE = PE - MASS(I) * MASS(J) / DSQRT(R2)
   20    CONTINUE
   30 CONTINUE
      RETURN
      END

      SUBROUTINE VERLET_INTEGRATE(N, NSTEPS, DT, EPS2,
     &                            MASS, POS, VEL, KE, PE)
      IMPLICIT NONE
      INTEGER N, NSTEPS, STEP, I, K
      DOUBLE PRECISION DT, EPS2, KE, PE
      DOUBLE PRECISION MASS(N), POS(3, N), VEL(3, N)
      DOUBLE PRECISION ACC(3, N)

      CALL COMPUTE_FORCES(N, MASS, POS, EPS2, ACC, PE)

      DO 200 STEP = 1, NSTEPS
         DO 110 I = 1, N
            DO 105 K = 1, 3
               VEL(K, I) = VEL(K, I) + 0.5D0 * DT * ACC(K, I)
               POS(K, I) = POS(K, I) + DT * VEL(K, I)
  105       CONTINUE
  110    CONTINUE

         CALL COMPUTE_FORCES(N, MASS, POS, EPS2, ACC, PE)

         DO 130 I = 1, N
            DO 125 K = 1, 3
               VEL(K, I) = VEL(K, I) + 0.5D0 * DT * ACC(K, I)
  125       CONTINUE
  130    CONTINUE
  200 CONTINUE

      KE = 0.0D0
      DO 300 I = 1, N
         KE = KE + 0.5D0 * MASS(I) * (
     &      VEL(1, I)**2 + VEL(2, I)**2 + VEL(3, I)**2)
  300 CONTINUE
      RETURN
      END
