C     Legacy Fortran 77 2D Heat Diffusion Solver
C     Demonstrates IMPLICIT typing, INCLUDE, COMMON blocks, SAVE, and stencils
      SUBROUTINE HEAT2D_STEP(U, UNEXT)
      IMPLICIT DOUBLE PRECISION (A-H, O-Z)
      IMPLICIT INTEGER (I-N)
      INCLUDE 'grid_params.inc'
      DOUBLE PRECISION U(NX, NY), UNEXT(NX, NY)
      INTEGER CALL_COUNT
      SAVE CALL_COUNT
      DATA CALL_COUNT /0/

      CALL_COUNT = CALL_COUNT + 1
      RX = ALPHA * DT / (DX * DX)
      RY = ALPHA * DT / (DY * DY)

      DO 20 J = 1, NY
         DO 10 I = 1, NX
            IF (I .EQ. 1 .OR. I .EQ. NX .OR.
     &          J .EQ. 1 .OR. J .EQ. NY) THEN
               UNEXT(I, J) = 0.0D0
            ELSE
               UNEXT(I, J) = U(I, J)
     &            + RX * (U(I+1, J) - 2.0D0 * U(I, J) + U(I-1, J))
     &            + RY * (U(I, J+1) - 2.0D0 * U(I, J) + U(I, J-1))
            END IF
   10    CONTINUE
   20 CONTINUE

      DO 40 J = 1, NY
         DO 30 I = 1, NX
            U(I, J) = UNEXT(I, J)
   30    CONTINUE
   40 CONTINUE

      STEP_COUNT = CALL_COUNT
      RETURN
      END

      SUBROUTINE HEAT2D_SOLVE(U, UNEXT)
      IMPLICIT DOUBLE PRECISION (A-H, O-Z)
      IMPLICIT INTEGER (I-N)
      INCLUDE 'grid_params.inc'
      DOUBLE PRECISION U(NX, NY), UNEXT(NX, NY)
      DOUBLE PRECISION ACCUM

      STEP_COUNT = 0
      DO 100 K = 1, NSTEPS
         CALL HEAT2D_STEP(U, UNEXT)
  100 CONTINUE

      ACCUM = 0.0D0
      DO 120 J = 1, NY
         DO 110 I = 1, NX
            ACCUM = ACCUM + U(I, J) * DX * DY
  110    CONTINUE
  120 CONTINUE
      TOTAL_HEAT = ACCUM
      RETURN
      END
