# TVDCTP-T Load Timeline

All times are minutes. Loads are kilograms.
D = delivery load, P = pickup load, T = total payload.

## Summary
| field | value |
| --- | --- |
| feasible | True |
| van_route | 3 -> 9 -> 7 -> 5 -> 12 -> 3 |
| used_drones | 2 |
| used_drone_sorties | 4 |
| total_cost | 814.755 |
| waiting_cost_reported | 54.713 |
| drone_energy_kwh | 16.877 |

## Van Load Timeline
| position | node | node_type | time | delivery_before | pickup_before | payload_before | van_delivered | van_picked_up | drone_delivery_launched | drone_pickup_recovered | delivery_after | pickup_after | payload_after | capacity_feasible |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 0 | 3 | warehouse | 106.349 | 117.000 | 0.000 | 117.000 | 0.000 | 0.000 | 0.000 | 0.000 | 117.000 | 0.000 | 117.000 | True |
| 1 | 9 | customer | 123.095 | 117.000 | 0.000 | 117.000 | 1.000 | 10.000 | 0.000 | 0.000 | 116.000 | 10.000 | 126.000 | True |
| 2 | 7 | customer | 157.830 | 116.000 | 10.000 | 126.000 | 14.000 | 7.000 | 20.000 | 0.000 | 82.000 | 17.000 | 99.000 | True |
| 3 | 5 | customer | 232.329 | 82.000 | 17.000 | 99.000 | 3.000 | 15.000 | 47.000 | 38.000 | 32.000 | 70.000 | 102.000 | True |
| 4 | 12 | customer | 286.409 | 32.000 | 70.000 | 102.000 | 18.000 | 3.000 | 14.000 | 15.000 | 0.000 | 88.000 | 88.000 | True |
| 5 | 3 | warehouse | 309.471 | 0.000 | 88.000 | 88.000 | 0.000 | 0.000 | 0.000 | 0.000 | 0.000 | 88.000 | 88.000 | True |
| 0 | 3 | warehouse | 106.349 | 0.000 | 0.000 | 0.000 | 0.000 | 0.000 | 0.000 | 0.000 | 0.000 | 0.000 | 0.000 | True |
| 1 | 3 | warehouse | 106.349 | 0.000 | 0.000 | 0.000 | 0.000 | 0.000 | 0.000 | 0.000 | 0.000 | 0.000 | 0.000 | True |

## Drone Load Timeline
| sortie_id | drone_id | event | node | route_leg | van_position | time | delivery_before | pickup_before | payload_before | delivered | picked_up | delivery_after | pickup_after | payload_after | energy_increment | cumulative_energy | capacity_feasible | battery_feasible |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | drone_0 | launch | 7 |  | 2 | 157.830 | 20.000 | 0.000 | 20.000 | 0.000 | 0.000 | 20.000 | 0.000 | 20.000 | 0.000 | 0.000 | True | True |
| 1 | drone_0 | serve_customer | 10 | 7->10 |  | 166.895 | 20.000 | 0.000 | 20.000 | 20.000 | 0.000 | 0.000 | 0.000 | 0.000 | 1.916 | 1.916 | True | True |
| 1 | drone_0 | recovery | 7 | 10->7 | 2 | 175.961 | 0.000 | 0.000 | 0.000 | 0.000 | 0.000 | 0.000 | 0.000 | 0.000 | 0.405 | 2.321 | True | True |
| 2 | drone_0 | launch | 12 |  | 4 | 286.409 | 14.000 | 0.000 | 14.000 | 0.000 | 0.000 | 14.000 | 0.000 | 14.000 | 0.000 | 0.000 | True | True |
| 2 | drone_0 | serve_customer | 13 | 12->13 |  | 292.885 | 14.000 | 0.000 | 14.000 | 14.000 | 15.000 | 0.000 | 15.000 | 15.000 | 1.045 | 1.045 | True | True |
| 2 | drone_0 | recovery | 12 | 13->12 | 4 | 299.361 | 0.000 | 15.000 | 15.000 | 0.000 | 0.000 | 0.000 | 15.000 | 15.000 | 1.099 | 2.144 | True | True |
| 3 | drone_0 | launch | 5 |  | 3 | 232.329 | 25.000 | 0.000 | 25.000 | 0.000 | 0.000 | 25.000 | 0.000 | 25.000 | 0.000 | 0.000 | True | True |
| 3 | drone_0 | serve_customer | 11 | 5->11 |  | 245.674 | 25.000 | 0.000 | 25.000 | 9.000 | 11.000 | 16.000 | 11.000 | 27.000 | 3.376 | 3.376 | True | True |
| 3 | drone_0 | serve_customer | 14 | 11->14 |  | 254.328 | 16.000 | 11.000 | 27.000 | 16.000 | 14.000 | 0.000 | 25.000 | 25.000 | 2.334 | 5.710 | True | True |
| 3 | drone_0 | recovery | 5 | 14->5 | 3 | 260.921 | 0.000 | 25.000 | 25.000 | 0.000 | 0.000 | 0.000 | 25.000 | 25.000 | 1.668 | 7.378 | True | True |
| 4 | drone_1 | launch | 5 |  | 3 | 232.329 | 22.000 | 0.000 | 22.000 | 0.000 | 0.000 | 22.000 | 0.000 | 22.000 | 0.000 | 0.000 | True | True |
| 4 | drone_1 | serve_customer | 8 | 5->8 |  | 243.794 | 22.000 | 0.000 | 22.000 | 7.000 | 9.000 | 15.000 | 9.000 | 24.000 | 2.614 | 2.614 | True | True |
| 4 | drone_1 | serve_customer | 6 | 8->6 |  | 248.088 | 15.000 | 9.000 | 24.000 | 15.000 | 4.000 | 0.000 | 13.000 | 13.000 | 1.051 | 3.665 | True | True |
| 4 | drone_1 | recovery | 5 | 6->5 | 3 | 257.045 | 0.000 | 13.000 | 13.000 | 0.000 | 0.000 | 0.000 | 13.000 | 13.000 | 1.370 | 5.035 | True | True |

## Drone Recovery Load Summary
| sortie_id | drone_id | recovery_node | recovery_position | recovery_time | recovery_delivery_load | recovery_pickup_load | recovery_total_payload | transferred_to_van |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | drone_0 | 7 | 2 | 175.961 | 0.000 | 0.000 | 0.000 | True |
| 2 | drone_0 | 12 | 4 | 299.361 | 0.000 | 15.000 | 15.000 | True |
| 3 | drone_0 | 5 | 3 | 260.921 | 0.000 | 25.000 | 25.000 | True |
| 4 | drone_1 | 5 | 3 | 257.045 | 0.000 | 13.000 | 13.000 | True |

## Physical Drone Routes
- physical_drone_0: 3 -> 7 -> 10 -> 7 -> 5 -> 11 -> 14 -> 5 -> 12 -> 13 -> 12
- physical_drone_1: 3 -> 5 -> 8 -> 6 -> 5

