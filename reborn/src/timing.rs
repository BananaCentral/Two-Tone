//! Exact, lazy action clocks. Time is measured in units where Speed 1
//! accumulates one turn per unit of time. One cycle is 40 rate-time units.
use std::cmp::Ordering;

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub(crate) struct Ratio {
    pub(crate) n: i128,
    pub(crate) d: i128,
}

fn gcd(mut a: u128, mut b: u128) -> u128 {
    while b != 0 {
        (a, b) = (b, a % b);
    }
    a
}

fn gcd64(mut a: u64, mut b: u64) -> u64 {
    while b != 0 {
        (a, b) = (b, a % b);
    }
    a
}

impl Ratio {
    pub(crate) const ZERO: Self = Self { n: 0, d: 1 };
    const ONE: Self = Self { n: 1, d: 1 };

    pub(crate) fn new(n: i128, d: i128) -> Option<Self> {
        if d <= 0 || n == i128::MIN {
            return None;
        }
        if let (Ok(n), Ok(d)) = (i64::try_from(n), i64::try_from(d)) {
            let g = gcd64(n.unsigned_abs(), d as u64) as i64;
            return Some(Self {
                n: i128::from(n / g),
                d: i128::from(d / g),
            });
        }
        let g = gcd(n.unsigned_abs(), d as u128) as i128;
        Some(Self { n: n / g, d: d / g })
    }
    fn small(self) -> Option<(i64, i64)> {
        Some((i64::try_from(self.n).ok()?, i64::try_from(self.d).ok()?))
    }
    #[inline]
    fn add(self, other: Self) -> Option<Self> {
        // Combat clocks usually contain small, nonnegative reduced ratios.
        // Two products of 31-bit values and their sum fit in signed 64 bits.
        let combined = self.n | self.d | other.n | other.d;
        if (0..=i128::from(i32::MAX)).contains(&combined) {
            let (n, d, m, e) = (self.n as u64, self.d as u64, other.n as u64, other.d as u64);
            let g = gcd64(d, e);
            let num = n * (e / g) + m * (d / g);
            let reduce = if g == 1 { 1 } else { gcd64(num, g) };
            return Some(Self {
                n: i128::from(num / reduce),
                d: i128::from((d / g) * (e / reduce)),
            });
        }
        self.add_large(other)
    }
    #[cold]
    #[inline(never)]
    fn add_large(self, other: Self) -> Option<Self> {
        if self.n == 0 {
            return Some(other);
        }
        if other.n == 0 {
            return Some(self);
        }
        if self.d == other.d {
            return Self::new(self.n.checked_add(other.n)?, self.d);
        }
        if let (Some((n, d)), Some((m, e))) = (self.small(), other.small()) {
            // For reduced inputs, any remaining common factor divides gcd(d, e).
            let g = gcd64(d as u64, e as u64) as i64;
            let a = e / g;
            let b = d / g;
            if let Some(num) = n
                .checked_mul(a)
                .and_then(|x| m.checked_mul(b).and_then(|y| x.checked_add(y)))
            {
                let reduce = if g == 1 {
                    1
                } else {
                    gcd64(num.unsigned_abs(), g as u64) as i64
                };
                if let Some(den) = b.checked_mul(e / reduce) {
                    return Some(Self {
                        n: i128::from(num / reduce),
                        d: i128::from(den),
                    });
                }
            }
        }
        let g = gcd(self.d as u128, other.d as u128) as i128;
        let num = self
            .n
            .checked_mul(other.d / g)?
            .checked_add(other.n.checked_mul(self.d / g)?)?;
        let reduce = if g == 1 {
            1
        } else {
            gcd(num.unsigned_abs(), g as u128) as i128
        };
        let n = num / reduce;
        if n == i128::MIN {
            return None;
        }
        Some(Self {
            n,
            d: (self.d / g).checked_mul(other.d / reduce)?,
        })
    }
    fn sub(self, other: Self) -> Option<Self> {
        if self == other {
            return Some(Self::ZERO);
        }
        if other.n == 0 {
            return Some(self);
        }
        let n = other.n.checked_neg()?;
        self.add(Self { n, d: other.d })
    }
    fn scale(self, n: i128) -> Option<Self> {
        if n == 0 || self.n == 0 {
            return Some(Self::ZERO);
        }
        if n == 1 {
            return Some(self);
        }
        if n == -1 {
            return Some(Self {
                n: self.n.checked_neg()?,
                d: self.d,
            });
        }
        if let (Some((num, den)), Ok(factor)) = (self.small(), i64::try_from(n)) {
            let g = gcd64(factor.unsigned_abs(), den as u64) as i64;
            if let Some(product) = num.checked_mul(factor / g) {
                return Self::new(i128::from(product), i128::from(den / g));
            }
        }
        let g = gcd(n.unsigned_abs(), self.d as u128) as i128;
        Self::new(self.n.checked_mul(n / g)?, self.d / g)
    }
    fn divide(self, n: u32) -> Option<Self> {
        if n == 0 {
            return None;
        }
        if n == 1 || self.n == 0 {
            return Some(self);
        }
        if let Some((num, den)) = self.small() {
            let g = gcd64(num.unsigned_abs(), u64::from(n)) as i64;
            if let Some(d) = den.checked_mul(i64::from(n) / g) {
                return Self::new(i128::from(num / g), i128::from(d));
            }
        }
        let g = gcd(self.n.unsigned_abs(), u128::from(n)) as i128;
        Self::new(self.n / g, self.d.checked_mul(i128::from(n) / g)?)
    }
    #[inline]
    fn cmp(self, other: Self) -> Option<Ordering> {
        if self.d == other.d {
            return Some(self.n.cmp(&other.n));
        }
        // Most combat deadlines have small, nonnegative numerators and
        // denominators. Their cross products fit in signed 64-bit integers.
        let combined = self.n | self.d | other.n | other.d;
        if (0..=i128::from(i32::MAX)).contains(&combined) {
            return Some(
                ((self.n as i64) * (other.d as i64)).cmp(&((other.n as i64) * (self.d as i64))),
            );
        }
        self.cmp_large(other)
    }
    #[cold]
    #[inline(never)]
    fn cmp_large(self, other: Self) -> Option<Ordering> {
        // Two signed 64-bit operands always have an exact i128 product.
        // This also covers cross products too large for the narrow path.
        if let (Some((n, d)), Some((m, e))) = (self.small(), other.small()) {
            return Some((i128::from(n) * i128::from(e)).cmp(&(i128::from(m) * i128::from(d))));
        }
        let signs = self.n.signum().cmp(&other.n.signum());
        if signs != Ordering::Equal {
            return Some(signs);
        }
        if let Some((a, b)) = self.n.checked_mul(other.d).zip(other.n.checked_mul(self.d)) {
            return Some(a.cmp(&b));
        }
        let g = gcd(self.d as u128, other.d as u128) as i128;
        Some(
            self.n
                .checked_mul(other.d / g)?
                .cmp(&other.n.checked_mul(self.d / g)?),
        )
    }
    pub(crate) fn cycle(self, rate_units_per_cycle: u32) -> Option<u64> {
        let x = self.scale(i128::from(rate_units_per_cycle))?;
        if x.n < 0 {
            return None;
        }
        // A turn exactly on a boundary belongs to the cycle that is ending.
        let ceil = x.n / x.d + i128::from(x.n % x.d != 0);
        u64::try_from(ceil.max(1)).ok()
    }
}

#[derive(Clone, Copy, Debug)]
struct Clock {
    speed: u32,
    progress: Ratio,
    at: Ratio,
    due: Option<Ratio>,
}
impl Clock {
    fn update_due(&mut self) -> Option<()> {
        self.due = if self.progress.n >= self.progress.d {
            Some(self.at)
        } else if self.speed == 0 {
            None
        } else if self.progress.n == 0 {
            Some(self.at.add(Ratio {
                n: 1,
                d: i128::from(self.speed),
            })?)
        } else {
            Some(
                self.at
                    .add(Ratio::ONE.sub(self.progress)?.divide(self.speed)?)?,
            )
        };
        Some(())
    }
    fn sync(&mut self, now: Ratio) -> Option<()> {
        if now == self.at {
            return Some(());
        }
        self.progress = self
            .progress
            .add(now.sub(self.at)?.scale(i128::from(self.speed))?)?;
        self.at = now;
        Some(())
    }
}

pub(crate) struct Timeline {
    clocks: [Clock; crate::MAX_UNITS],
    len: usize,
    pub(crate) now: Ratio,
}
/// A selection made from the current clocks. Discard it if combat changes
/// health, speed or progress before the turn is consumed.
#[derive(Clone, Copy)]
pub(crate) struct TurnPlan {
    due: Ratio,
    ties: [usize; crate::MAX_UNITS],
    count: usize,
}
impl Timeline {
    pub(crate) fn has_ready(&self, alive: &[bool; crate::MAX_UNITS]) -> Option<bool> {
        for (i, clock) in self.clocks[..self.len].iter().enumerate() {
            if alive[i] {
                if let Some(due) = clock.due {
                    if due.cmp(self.now)? != Ordering::Greater {
                        return Some(true);
                    }
                }
            }
        }
        Some(false)
    }
    pub(crate) fn progress_at_now(&self, i: usize) -> Option<Ratio> {
        let mut clock = self.clocks[i];
        clock.sync(self.now)?;
        Some(clock.progress)
    }
    /// Convert the fixed-speed fast path at the instant of the last turn.
    pub(crate) fn from_turns(
        speeds: &[u32],
        turns: &[u32; crate::MAX_UNITS],
        now: Ratio,
    ) -> Option<Self> {
        let empty = Clock {
            speed: 0,
            progress: Ratio::ZERO,
            at: now,
            due: None,
        };
        let mut clocks = [empty; crate::MAX_UNITS];
        for (i, &speed) in speeds.iter().enumerate() {
            let progress = now
                .scale(i128::from(speed))?
                .sub(Ratio::new(i128::from(turns[i]), 1)?)?;
            clocks[i] = Clock {
                speed,
                progress,
                at: now,
                due: None,
            };
            clocks[i].update_due()?;
        }
        Some(Self {
            clocks,
            len: speeds.len(),
            now,
        })
    }
    /// Returns None on arithmetic overflow, Some(None) when nobody can act.
    pub(crate) fn take_next(&mut self, alive: &[bool; crate::MAX_UNITS]) -> Option<Option<usize>> {
        self.take_next_with_ties(alive, None)
    }
    pub(crate) fn take_next_with_ties(
        &mut self,
        alive: &[bool; crate::MAX_UNITS],
        rng: Option<&mut crate::Random>,
    ) -> Option<Option<usize>> {
        let Some(plan) = self.plan_next(alive)? else {
            return Some(None);
        };
        self.consume_plan(plan, rng).map(Some)
    }

    /// Find the next instant and all ties in one pass. No randomness is
    /// consumed until the caller commits to this plan.
    pub(crate) fn plan_next(
        &mut self,
        alive: &[bool; crate::MAX_UNITS],
    ) -> Option<Option<TurnPlan>> {
        let mut best: Option<(usize, Ratio)> = None;
        let mut ties = [0; crate::MAX_UNITS];
        let mut count = 0;
        for (i, clock) in self.clocks[..self.len].iter().enumerate() {
            if !alive[i] {
                continue;
            }
            if let Some(due) = clock.due {
                match best {
                    None => {
                        best = Some((i, due));
                        ties[0] = i;
                        count = 1;
                    }
                    Some((_, previous)) => match due.cmp(previous)? {
                        Ordering::Less => {
                            best = Some((i, due));
                            ties[0] = i;
                            count = 1;
                        }
                        Ordering::Equal => {
                            ties[count] = i;
                            count += 1;
                        }
                        Ordering::Greater => {}
                    },
                }
            }
        }
        let Some((first, due)) = best else {
            return Some(None);
        };
        debug_assert_eq!(ties[0], first);
        if due.cmp(self.now)? == Ordering::Greater {
            self.now = due;
        }
        Some(Some(TurnPlan { due, ties, count }))
    }

    /// Consume only a plan whose clocks have not changed since planning.
    pub(crate) fn consume_plan(
        &mut self,
        plan: TurnPlan,
        mut rng: Option<&mut crate::Random>,
    ) -> Option<usize> {
        let TurnPlan { due, ties, count } = plan;
        let i = if count > 1 {
            rng.as_mut()
                .map_or(ties[0], |r| ties[r.below(count as u64) as usize])
        } else {
            ties[0]
        };
        self.now = due;
        let clock = &mut self.clocks[i];
        if due == clock.at {
            // An advance may have made multiple turns ready at the same instant.
            clock.progress = clock.progress.sub(Ratio::ONE)?;
            clock.update_due()?;
        } else {
            // A future turn consumes exactly one unit of progress. Schedule
            // its successor directly from the known zero-progress boundary.
            clock.at = due;
            clock.progress = Ratio::ZERO;
            if clock.speed == 0 {
                return None;
            }
            clock.due = Some(due.add(Ratio {
                n: 1,
                d: i128::from(clock.speed),
            })?);
        }
        Some(i)
    }
    pub(crate) fn change_speed(&mut self, i: usize, speed: u32) -> Option<()> {
        let clock = &mut self.clocks[i];
        clock.sync(self.now)?;
        clock.speed = speed;
        clock.update_due()
    }
    pub(crate) fn adjust(&mut self, i: usize, quarters: i32) -> Option<()> {
        if quarters == 0 {
            return Some(());
        }
        let clock = &mut self.clocks[i];
        // With unchanged Speed, an adjustment shifts the deadline by
        // -advance / Speed. Keep the clock's reference time until it needs
        // synchronization. Immediate turns retain excess progress via the
        // general path below.
        if clock.speed > 0 {
            let future = (|| {
                let due = clock.due?;
                if due.cmp(self.now)? != Ordering::Greater {
                    return None;
                }
                let shift = Ratio::new(i128::from(quarters), 400 * i128::from(clock.speed))?;
                let shifted = due.sub(shift)?;
                if shifted.cmp(self.now)? != Ordering::Greater {
                    return None;
                }
                let progress = clock.progress.add(Ratio::new(i128::from(quarters), 400)?)?;
                Some((shifted, progress))
            })();
            if let Some((due, progress)) = future {
                clock.due = Some(due);
                clock.progress = progress;
                return Some(());
            }
        }
        clock.sync(self.now)?;
        clock.progress = clock.progress.add(Ratio::new(i128::from(quarters), 400)?)?;
        clock.update_due()
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn narrow_timeline_reports_arithmetic_overflow() {
        let now = Ratio::new(i128::MAX, 1).unwrap();
        assert!(Timeline::from_turns(&[2], &[0; crate::MAX_UNITS], now).is_none());
    }
    fn alive() -> [bool; crate::MAX_UNITS] {
        [true; crate::MAX_UNITS]
    }
    // The original synchronization path provides an independent scheduling
    // reference for the deadline-shift fast path.
    fn reference_adjust(t: &mut Timeline, i: usize, quarters: i32) -> Option<()> {
        let clock = &mut t.clocks[i];
        clock.sync(t.now)?;
        clock.progress = clock.progress.add(Ratio::new(i128::from(quarters), 400)?)?;
        clock.update_due()
    }
    fn reference_turn(t: &mut Timeline, alive: &[bool; crate::MAX_UNITS]) -> Option<Option<usize>> {
        let mut best: Option<(usize, Ratio)> = None;
        for (i, clock) in t.clocks[..t.len].iter().enumerate() {
            if !alive[i] {
                continue;
            }
            if let Some(due) = clock.due {
                if best.is_none() || due.cmp(best?.1)? == Ordering::Less {
                    best = Some((i, due));
                }
            }
        }
        let Some((i, due)) = best else {
            return Some(None);
        };
        t.now = due;
        let clock = &mut t.clocks[i];
        if due == clock.at {
            clock.progress = clock.progress.sub(Ratio::ONE)?;
        } else {
            clock.at = due;
            clock.progress = Ratio::ZERO;
        }
        clock.update_due()?;
        Some(Some(i))
    }
    #[test]
    fn deadline_shifts_match_synchronized_reference() {
        let speeds = [5, 20, 25, 30, 35, 15, 10, 40];
        let mut random = 123456789u64;
        for _ in 0..200 {
            let mut fast =
                Timeline::from_turns(&speeds, &[0; crate::MAX_UNITS], Ratio::ZERO).unwrap();
            let mut reference =
                Timeline::from_turns(&speeds, &[0; crate::MAX_UNITS], Ratio::ZERO).unwrap();
            for _ in 0..35 {
                random = random.wrapping_mul(6364136223846793005).wrapping_add(1);
                let i = ((random >> 32) % 8) as usize;
                let q = [-400, -100, -80, 0, 40, 80, 100, 400][((random >> 40) % 8) as usize];
                match (random >> 48) % 4 {
                    0 => assert_eq!(fast.adjust(i, q), reference_adjust(&mut reference, i, q)),
                    1 => {
                        let speed = ((random >> 24) % 41) as u32;
                        assert_eq!(
                            fast.change_speed(i, speed),
                            reference.change_speed(i, speed)
                        );
                    }
                    _ => assert_eq!(
                        fast.take_next(&alive()),
                        reference_turn(&mut reference, &alive())
                    ),
                }
                assert_eq!(fast.now, reference.now);
                for i in 0..8 {
                    let (mut a, mut b) = (fast.clocks[i], reference.clocks[i]);
                    assert_eq!(a.due, b.due);
                    a.sync(fast.now).unwrap();
                    b.sync(reference.now).unwrap();
                    assert_eq!(a.progress, b.progress);
                }
            }
        }
    }
    #[test]
    fn speed_change_retains_progress() {
        let mut t = Timeline::from_turns(&[20, 10], &[0; crate::MAX_UNITS], Ratio::ZERO).unwrap();
        assert_eq!(t.take_next(&alive()), Some(Some(0))); // time 1/20
        t.change_speed(1, 20).unwrap(); // half a turn already accrued
        assert_eq!(t.take_next(&alive()), Some(Some(1)));
        assert_eq!(t.now, Ratio::new(3, 40).unwrap());
    }
    #[test]
    fn advance_delay_and_zero_speed() {
        let mut t = Timeline::from_turns(&[20, 10], &[0; crate::MAX_UNITS], Ratio::ZERO).unwrap();
        t.adjust(1, 400).unwrap(); // immediately ready
        assert_eq!(t.take_next(&alive()), Some(Some(1)));
        t.adjust(1, -400).unwrap(); // negative progress
        t.change_speed(0, 0).unwrap();
        assert_eq!(t.take_next(&alive()), Some(Some(1)));
        assert_eq!(t.now, Ratio::new(1, 5).unwrap());
        t.change_speed(1, 0).unwrap();
        assert_eq!(t.take_next(&alive()), Some(None));
        t.adjust(0, 400).unwrap();
        assert_eq!(t.take_next(&alive()), Some(Some(0)));
    }
    #[test]
    fn multiple_advanced_turns_keep_the_remainder() {
        let mut t = Timeline::from_turns(&[20, 10], &[0; crate::MAX_UNITS], Ratio::ZERO).unwrap();
        t.adjust(1, 850).unwrap();
        assert_eq!(t.take_next(&alive()), Some(Some(1)));
        assert_eq!(t.now, Ratio::ZERO);
        assert_eq!(t.take_next(&alive()), Some(Some(1)));
        assert_eq!(t.now, Ratio::ZERO);
        assert_eq!(t.clocks[1].progress, Ratio::new(1, 8).unwrap());
        assert_eq!(t.take_next(&alive()), Some(Some(0)));
        assert_eq!(t.now, Ratio::new(1, 20).unwrap());
    }

    #[test]
    fn narrow_arithmetic_matches_wide_reference() {
        fn reference(n: i128, d: i128) -> Ratio {
            let g = gcd(n.unsigned_abs(), d as u128) as i128;
            Ratio { n: n / g, d: d / g }
        }
        for a in -37..=37i128 {
            for b in 1..=19i128 {
                let x = Ratio::new(a, b).unwrap();
                let y = Ratio::new(31 - a, 23 - b).unwrap();
                assert_eq!(
                    x.add(y),
                    Some(reference(a * (23 - b) + (31 - a) * b, b * (23 - b)))
                );
                assert_eq!(
                    x.sub(y),
                    Some(reference(a * (23 - b) - (31 - a) * b, b * (23 - b)))
                );
                assert_eq!(x.scale(17), Some(reference(a * 17, b)));
                assert_eq!(x.divide(13), Some(reference(a, b * 13)));
                assert_eq!(x.cmp(y), Some((a * (23 - b)).cmp(&((31 - a) * b))));
            }
        }
        let large = Ratio::new(1i128 << 90, (1i128 << 70) + 1).unwrap();
        assert_eq!(
            large.add(Ratio::ONE),
            Some(reference(large.n + large.d, large.d))
        );
    }

    #[test]
    fn comparison_handles_large_signed_products() {
        let max = i128::from(i64::MAX);
        let cases = [
            (max, max - 1, max - 1, max),
            (-max, max - 1, 1 - max, max),
            (-max, max - 1, max, max - 1),
            (max - 2, max - 1, max - 1, max),
        ];
        for (a, b, c, d) in cases {
            let left = Ratio::new(a, b).unwrap();
            let right = Ratio::new(c, d).unwrap();
            assert_eq!(left.cmp(right), Some((a * d).cmp(&(c * b))));
        }
        let wide = Ratio::new(1 << 90, (1 << 70) + 1).unwrap();
        assert_eq!(wide.cmp(Ratio::ONE), Some(Ordering::Greater));
        assert_eq!(Ratio::ONE.cmp(wide), Some(Ordering::Less));
    }

    #[test]
    fn cycles_include_exact_boundary() {
        assert_eq!(Ratio::new(1, 20).unwrap().cycle(20), Some(1));
        assert_eq!(Ratio::new(3, 40).unwrap().cycle(20), Some(2));
        assert_eq!(Ratio::ZERO.cycle(20), Some(1));
    }
}
