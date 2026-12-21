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

impl Ratio {
    pub(crate) const ZERO: Self = Self { n: 0, d: 1 };
    const ONE: Self = Self { n: 1, d: 1 };

    pub(crate) fn new(n: i128, d: i128) -> Option<Self> {
        if d <= 0 || n == i128::MIN {
            return None;
        }
        let g = gcd(n.unsigned_abs(), d as u128) as i128;
        Some(Self { n: n / g, d: d / g })
    }
    fn add(self, other: Self) -> Option<Self> {
        let g = gcd(self.d as u128, other.d as u128) as i128;
        let a = other.d / g;
        let b = self.d / g;
        Self::new(
            self.n
                .checked_mul(a)?
                .checked_add(other.n.checked_mul(b)?)?,
            self.d.checked_mul(a)?,
        )
    }
    fn sub(self, other: Self) -> Option<Self> {
        self.add(Self::new(other.n.checked_neg()?, other.d)?)
    }
    fn scale(self, n: i128) -> Option<Self> {
        let g = gcd(n.unsigned_abs(), self.d as u128) as i128;
        Self::new(self.n.checked_mul(n / g)?, self.d / g)
    }
    fn divide(self, n: u32) -> Option<Self> {
        if n == 0 {
            return None;
        }
        let g = gcd(self.n.unsigned_abs(), u128::from(n)) as i128;
        Self::new(self.n / g, self.d.checked_mul(i128::from(n) / g)?)
    }
    fn cmp(self, other: Self) -> Option<Ordering> {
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
        self.due = if self.progress.cmp(Ratio::ONE)? != Ordering::Less {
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
        self.clocks[i].sync(due)?;
        self.clocks[i].progress = self.clocks[i].progress.sub(Ratio::ONE)?;
        self.clocks[i].update_due()?;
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
    fn cycles_include_exact_boundary() {
        assert_eq!(Ratio::new(1, 20).unwrap().cycle(20), Some(1));
        assert_eq!(Ratio::new(3, 40).unwrap().cycle(20), Some(2));
        assert_eq!(Ratio::ZERO.cycle(20), Some(1));
    }
}
