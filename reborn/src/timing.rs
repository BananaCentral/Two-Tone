//! Exact, lazy action clocks. Time is measured in units where Speed 1
//! accumulates one turn per unit of time. Cycle boundaries are k / Cycle Value.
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
    fn add(self, other: Self) -> Option<Self> {
        if self.n == 0 {
            return Some(other);
        }
        if other.n == 0 {
            return Some(self);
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
        let n = other.n.checked_neg()?;
        self.add(Self { n, d: other.d })
    }
    fn scale(self, n: i128) -> Option<Self> {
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
        if let Some((num, den)) = self.small() {
            let g = gcd64(num.unsigned_abs(), u64::from(n)) as i64;
            if let Some(d) = den.checked_mul(i64::from(n) / g) {
                return Self::new(i128::from(num / g), i128::from(d));
            }
        }
        let g = gcd(self.n.unsigned_abs(), u128::from(n)) as i128;
        Self::new(self.n / g, self.d.checked_mul(i128::from(n) / g)?)
    }
    fn cmp(self, other: Self) -> Option<Ordering> {
        if self.d == other.d {
            return Some(self.n.cmp(&other.n));
        }
        let signs = self.n.signum().cmp(&other.n.signum());
        if signs != Ordering::Equal {
            return Some(signs);
        }
        // Cross products usually fit. Avoid a GCD unless they overflow.
        if let (Some((n, d)), Some((m, e))) = (self.small(), other.small()) {
            if let Some((a, b)) = n.checked_mul(e).zip(m.checked_mul(d)) {
                return Some(a.cmp(&b));
            }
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
    pub(crate) fn cycle(self, cycle_value: u32) -> Option<u64> {
        let x = self.scale(i128::from(cycle_value))?;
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
    clocks: [Clock; 8],
    len: usize,
    pub(crate) now: Ratio,
}
impl Timeline {
    /// Convert the fixed-speed fast path at the instant of the last turn.
    pub(crate) fn from_turns(speeds: &[u16], turns: &[u32; 8], now: Ratio) -> Option<Self> {
        let empty = Clock {
            speed: 0,
            progress: Ratio::ZERO,
            at: now,
            due: None,
        };
        let mut clocks = [empty; 8];
        for (i, &speed) in speeds.iter().enumerate() {
            let progress = now
                .scale(i128::from(speed))?
                .sub(Ratio::new(i128::from(turns[i]), 1)?)?;
            clocks[i] = Clock {
                speed: u32::from(speed),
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
    pub(crate) fn take_next(&mut self, alive: &[bool; 8]) -> Option<Option<usize>> {
        let mut best: Option<(usize, Ratio)> = None;
        for (i, clock) in self.clocks[..self.len].iter().enumerate() {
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
        self.now = due;
        let clock = &mut self.clocks[i];
        if due == clock.at {
            // An advance may have made multiple turns ready at the same instant.
            clock.progress = clock.progress.sub(Ratio::ONE)?;
        } else {
            // A future due time is the exact instant progress reaches one.
            clock.at = due;
            clock.progress = Ratio::ZERO;
        }
        clock.update_due()?;
        Some(Some(i))
    }
    pub(crate) fn change_speed(&mut self, i: usize, speed: u32) -> Option<()> {
        let clock = &mut self.clocks[i];
        clock.sync(self.now)?;
        clock.speed = speed;
        clock.update_due()
    }
    pub(crate) fn adjust(&mut self, i: usize, quarters: i32) -> Option<()> {
        let clock = &mut self.clocks[i];
        clock.sync(self.now)?;
        clock.progress = clock.progress.add(Ratio::new(i128::from(quarters), 400)?)?;
        clock.update_due()
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    fn alive() -> [bool; 8] {
        [true; 8]
    }
    #[test]
    fn speed_change_retains_progress() {
        let mut t = Timeline::from_turns(&[20, 10], &[0; 8], Ratio::ZERO).unwrap();
        assert_eq!(t.take_next(&alive()), Some(Some(0))); // time 1/20
        t.change_speed(1, 20).unwrap(); // half a turn already accrued
        assert_eq!(t.take_next(&alive()), Some(Some(1)));
        assert_eq!(t.now, Ratio::new(3, 40).unwrap());
    }
    #[test]
    fn advance_delay_and_zero_speed() {
        let mut t = Timeline::from_turns(&[20, 10], &[0; 8], Ratio::ZERO).unwrap();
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
        let mut t = Timeline::from_turns(&[20, 10], &[0; 8], Ratio::ZERO).unwrap();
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
    fn cycles_include_exact_boundary() {
        assert_eq!(Ratio::new(1, 20).unwrap().cycle(20), Some(1));
        assert_eq!(Ratio::new(3, 40).unwrap().cycle(20), Some(2));
        assert_eq!(Ratio::ZERO.cycle(20), Some(1));
    }
}
