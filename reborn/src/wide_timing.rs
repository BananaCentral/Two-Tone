//! Exact fallback for timelines whose reduced fractions exceed i128.
use num_bigint::BigInt;
use num_rational::BigRational as Rational;
use num_traits::{One, ToPrimitive, Zero};

#[derive(Clone)]
struct Clock {
    speed: u32,
    progress: Rational,
    at: Rational,
    due: Option<Rational>,
}
impl Clock {
    fn update_due(&mut self) {
        self.due = if self.progress >= Rational::one() {
            Some(self.at.clone())
        } else if self.speed == 0 {
            None
        } else {
            Some(&self.at + (Rational::one() - &self.progress) / BigInt::from(self.speed))
        };
    }
    fn sync(&mut self, now: &Rational) {
        self.progress += (now - &self.at) * BigInt::from(self.speed);
        self.at = now.clone();
    }
}

pub(crate) struct WideTimeline {
    clocks: Vec<Clock>,
    pub(crate) now: Rational,
}
impl WideTimeline {
    pub(crate) fn from_turns(speeds: &[u16], turns: &[u32; 8], n: u32, d: u16) -> Self {
        let now = Rational::new(n.into(), d.into());
        let clocks = speeds
            .iter()
            .enumerate()
            .map(|(i, &speed)| {
                let mut clock = Clock {
                    speed: u32::from(speed),
                    progress: &now * BigInt::from(speed) - Rational::from_integer(turns[i].into()),
                    at: now.clone(),
                    due: None,
                };
                clock.update_due();
                clock
            })
            .collect();
        Self { clocks, now }
    }
    pub(crate) fn take_next(&mut self, alive: &[bool; 8]) -> Option<usize> {
        let (i, due) = self
            .clocks
            .iter()
            .enumerate()
            .filter(|(i, c)| alive[*i] && c.due.is_some())
            .min_by(|(i, a), (j, b)| a.due.cmp(&b.due).then(i.cmp(j)))
            .map(|(i, c)| (i, c.due.clone().unwrap()))?;
        self.now = due.clone();
        let clock = &mut self.clocks[i];
        if due == clock.at {
            clock.progress -= Rational::one();
        } else {
            clock.at = due;
            clock.progress = Rational::zero();
        }
        clock.update_due();
        Some(i)
    }
    pub(crate) fn change_speed(&mut self, i: usize, speed: u32) {
        let clock = &mut self.clocks[i];
        clock.sync(&self.now);
        clock.speed = speed;
        clock.update_due();
    }
    pub(crate) fn adjust(&mut self, i: usize, quarters: i32) {
        let clock = &mut self.clocks[i];
        clock.sync(&self.now);
        clock.progress += Rational::new(quarters.into(), 400.into());
        clock.update_due();
    }
    pub(crate) fn cycle(&self, value: u32) -> Option<u64> {
        let scaled = &self.now * BigInt::from(value);
        if scaled < Rational::zero() {
            return None;
        }
        let ceil = scaled.ceil().to_integer().to_u64()?;
        Some(ceil.max(1))
    }
}
