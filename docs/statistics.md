# Statistics notes

The measured values live in `results/*.json`. This page explains how to read them.

## Why a 2-D 3-sigma ellipse holds 98.9%, not 99.7%
In one dimension, 99.7% of a Gaussian lies within 3 sigma of the mean. A touchdown point has two coordinates. Scale each
axis by its own sigma and call the distance from the centre `d`. For a 2-D Gaussian, `d^2` follows a chi-square
distribution with two degrees of freedom, whose CDF is simple:

    P(d <= k) = 1 - exp(-k^2 / 2)

With `k = 3` that is `1 - exp(-4.5) = 0.98889`. A point has two chances to be far out, so fewer points fit inside.
To hold 99.7% in two dimensions, `k` has to be about 3.41.

## Why the measured containment is lower
`results/run_summaries.json` stores the share of cases inside the ellipse next to the Gaussian value. The measured share is
lower, because the touchdown points are not Gaussian. Most cases end within centimetres of the pad centre. A few hit a
limit on the way (tilt, minimum or maximum thrust) and land much farther out. These heavy tails do two things:

- they inflate the covariance, so the ellipse is wider than the typical spread
- they still leave more points outside than a Gaussian would

So the ellipse is a summary of spread, not a promise about risk. For risk, use the measured containment, the percentiles
and the violation counts.

## How many cases are enough
`results/convergence.json` re-estimates the ellipse axes and the 95th-percentile miss from the first N cases. The first N
cases of a run are a valid N-case run, because each case has its own random stream. The 95% intervals come from a
bootstrap: resample the N cases with replacement 500 times and take the middle 95% of the estimates.

- The 95th-percentile miss settles quickly. Its interval shrinks close to `1 / sqrt(N)`.
- The long ellipse axis settles slowly, and its interval can even grow when N grows. A covariance squares each distance,
  so one new far-out case moves it. The bootstrap only knows the outliers it has seen, so intervals at small N are too
  confident.
- "Enough" in the file means that every tracked interval is within 5% of its estimate. If only the percentile matters,
  far fewer cases do.

## What the Sobol indices mean
Sobol indices split the variance of one output between the inputs.

- **First order (S1):** the share explained by one input alone, averaged over all the others.
- **Total (ST):** that share plus every interaction the input takes part in.

If S1 and ST are close, the input acts on its own. If ST is much larger, it matters through combinations. If the S1
values add up to much less than 1, interactions carry the rest.

**Raw miss does not settle here.** A handful of crashes hold most of the variance, so the indices change from sample to
sample. Results are marked `settled: false` when any 95% half-width is above 0.10. Do not rank inputs from those.
The same study on `log10(miss)` does settle. It answers a slightly different question: what moves the *typical* miss.

Read it together with the failure rules. In the stress run, wind explains the typical miss, but low start mass explains
the failures. A light vehicle starts with less propellant, because the dry mass is fixed. One index cannot show both.

## How the failure rules are made
A depth-3 decision tree is fitted to the stress run, with failing and passing cases given equal total weight because
failures are rare. Each path to a failing leaf becomes one sentence. The rules are then scored on a second run with
another seed, which the tree never saw. Matching a rule means higher risk, not certain failure: compare the failure rate
among matched cases with the overall rate.
