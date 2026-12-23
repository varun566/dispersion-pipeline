# Assumptions

All numbers are illustrative. They describe no real vehicle and use only public, textbook physics.

## Vehicle
| Quantity | Value |
|---|---|
| Thrust range | 180 kN to 600 kN |
| Specific impulse | 282 s, constant |
| Dry mass | 20 t (25 t at the start of the burn) |
| Drag coefficient, area | 1.0, 10.5 m^2, constant |
| Thrust tilt limit | 25 degrees from vertical |

The vehicle, start state and sigmas match the companion repo `booster-gnc-sim`, so both guidance laws
can be compared on the same cases.

## Dynamics
- Three degrees of freedom: a point mass with variable mass. There is no attitude motion, so thrust turns instantly.
- Flat, non-rotating pad frame (east, north, up) with constant gravity.
- Troposphere layer of the 1976 U.S. Standard Atmosphere only. It is valid below 11 km. Cases start near 1.5 km.
- Wind is constant in height and time within a case. There are no gusts and no wind shear.
- Navigation is perfect: guidance sees the true state. It does not know the dispersed thrust, Isp, drag or wind.
- RK4 with a 0.02 s step. The command is held over each step.
- The engine cuts out for good when the mass reaches dry mass.
- The flight ends when the vehicle crosses the pad height. Landing legs and ground contact are not modelled.

## Guidance
- ZEM/ZEV to a gate 10 m above the pad: `a = 6 ZEM / tgo^2 - 2 ZEV / tgo`, with a vertical speed of -2 m/s at the gate.
- `choose_tf` runs once at the start. It picks the shortest time-to-go (5 to 60 s, 0.25 s steps) whose
  first command fits the tilt limit and lies between minimum thrust and 90% of maximum thrust.
- If no time-to-go fits, the terminal controller flies the whole descent. That case will usually fail, and it is counted.
- Below the gate, or in the last 0.5 s of the ZEM/ZEV leg, a PD controller holds the pad centre and slows to -1 m/s.

### PDG plugin
- `--guidance pdg` flies the companion repo's closed loop unchanged: a convex plan re-solved at 4 Hz to a gate at
  10 m, then its own terminal controller at 1 m/s. Its planner ignores drag.
- "Fuel-optimal" applies to each plan, not to the closed loop. The open-loop nominal optimum takes 17.5 s. In flight,
  drag slows the vehicle, it falls behind the plan, and the companion's replanner stretches the time-to-go. The gate
  comes at 25.8 s, against 21.2 s for ZEM/ZEV. The slow last 10 m adds more hover time. This is why PDG burns more
  propellant here.

## Dispersions (default, one sigma)
| Input | Mean | Sigma |
|---|---|---|
| Thrust scale | 1.0 | 0.02 |
| Isp scale | 1.0 | 0.01 |
| Drag coefficient scale | 1.0 | 0.10 |
| Wind east, north | 0 m/s | 5 m/s |
| Mass | 25,000 kg | 500 kg |
| Position east, north | 400 m, -300 m | 50 m |
| Altitude | 1,500 m | 100 m |
| Velocity east, north, up | -20, 15, -90 m/s | 5 m/s |

Inputs are independent. Real wind components and state errors are often correlated.

## Sampling
- Each case draws 12 uniforms from its own stream, seeded by `(run seed, case id)`. Each uniform goes through
  the inverse CDF of its input's distribution: `normal`, `uniform` or `truncated_normal`.
- Latin hypercube sampling gives every input exactly one case per stratum. The strata depend on the number of
  cases, so changing `cases` changes every case. Plain sampling keeps existing cases when a run grows.
- An input left out of a config keeps its default distribution. `run.json` stores the full resolved config.
- Byte-for-byte reproducibility holds on one platform with the same package versions. Another CPU or math library
  can change the last digits.

## Limits
A case is flagged when its miss is above 1 m, its touchdown speed is above 2 m/s, it runs out of
propellant, or it does not land within 120 s.
