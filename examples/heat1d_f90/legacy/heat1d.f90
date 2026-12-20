! heat1d.f90 - 1D Heat Diffusion Example in Fortran 90 (MIT License)
!
! Simulates heat diffusing along a 1D rod with fixed zero-temperature ends
! using an explicit finite-difference scheme:
!     u_next(i) = u(i) + r * (u(i - 1) - 2.0 * u(i) + u(i + 1))
!
! Two core routines for AMOHC Fortran porting exercises:
!   1. step_heat       - advance the 1D temperature grid (1-based indexing)
!   2. compute_l2_norm - compute the Euclidean (L2) norm of the grid

module heat_kernels
  use, intrinsic :: iso_fortran_env, only: wp => real64
  implicit none
  private
  public :: wp, step_heat, compute_l2_norm
contains

  ! Advance the 1D temperature grid by one explicit Euler time step.
  ! Endpoints i = 1 and i = n are held fixed at 0.0 (Dirichlet BCs).
  subroutine step_heat(u, u_next, n, r)
    integer, intent(in) :: n
    real(wp), intent(in) :: u(n)
    real(wp), intent(out) :: u_next(n)
    real(wp), intent(in) :: r
    integer :: i

    u_next(1) = 0.0_wp
    do i = 2, n - 1
      u_next(i) = u(i) + r * (u(i - 1) - 2.0_wp * u(i) + u(i + 1))
    end do
    u_next(n) = 0.0_wp
  end subroutine step_heat

  ! Compute the Euclidean (L2) norm sqrt(sum(u**2)) of the temperature grid.
  pure function compute_l2_norm(u, n) result(norm_val)
    integer, intent(in) :: n
    real(wp), intent(in) :: u(n)
    real(wp) :: norm_val
    real(wp) :: sum_sq
    integer :: i

    sum_sq = 0.0_wp
    do i = 1, n
      sum_sq = sum_sq + u(i) * u(i)
    end do
    norm_val = sqrt(sum_sq)
  end function compute_l2_norm

end module heat_kernels

program heat1d_main
  use heat_kernels, only: wp, step_heat, compute_l2_norm
  implicit none

  integer, parameter :: GRID_POINTS = 501
  integer, parameter :: TIME_STEPS = 5000
  integer, parameter :: REPORT_EVERY = 1000
  real(wp), parameter :: DIFFUSION_R = 0.25_wp
  real(wp), parameter :: PI_VAL = 3.14159265358979323846_wp

  real(wp), allocatable :: u(:), u_next(:), tmp(:)
  real(wp) :: x
  integer :: i, step, mid_idx

  allocate(u(GRID_POINTS), u_next(GRID_POINTS), tmp(GRID_POINTS))

  do i = 1, GRID_POINTS
    x = real(i - 1, wp) / real(GRID_POINTS - 1, wp)
    u(i) = sin(PI_VAL * x)
  end do
  u(1) = 0.0_wp
  u(GRID_POINTS) = 0.0_wp

  mid_idx = (GRID_POINTS + 1) / 2
  write(*, '(A,I0,A,F0.12,A,F0.12)') &
    'step=', 0, ' l2_norm=', compute_l2_norm(u, GRID_POINTS), ' mid=', u(mid_idx)

  do step = 1, TIME_STEPS
    call step_heat(u, u_next, GRID_POINTS, DIFFUSION_R)
    tmp = u
    u = u_next
    u_next = tmp

    if (mod(step, REPORT_EVERY) == 0) then
      write(*, '(A,I0,A,F0.12,A,F0.12)') &
        'step=', step, ' l2_norm=', compute_l2_norm(u, GRID_POINTS), ' mid=', u(mid_idx)
    end if
  end do

  deallocate(u, u_next, tmp)
end program heat1d_main
