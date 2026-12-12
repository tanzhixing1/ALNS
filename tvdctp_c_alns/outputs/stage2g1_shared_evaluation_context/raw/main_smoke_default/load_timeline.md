# TVDCTP-T Load Timeline

All times are minutes. Loads are kilograms.
D = delivery load, P = pickup load, T = total payload.

## Summary
| field | value |
| --- | --- |
| feasible | True |
| van_route | 3 -> 7 -> 8 -> 5 -> 4 |
| used_drones | 1 |
| used_drone_sorties | 2 |
| total_cost | 633.023 |
| waiting_cost_reported | 11.528 |
| drone_energy_kwh | 9.338 |

## Van Load Timeline
| position | node | node_type | time | delivery_before | pickup_before | payload_before | van_delivered | van_picked_up | drone_delivery_launched | drone_pickup_recovered | delivery_after | pickup_after | payload_after | capacity_feasible |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 0 | 3 | warehouse | 106.349 | 74.000 | 0.000 | 74.000 | 0.000 | 0.000 | 20.000 | 0.000 | 54.000 | 0.000 | 54.000 | True |
| 1 | 7 | customer | 150.539 | 54.000 | 0.000 | 54.000 | 8.000 | 1.000 | 0.000 | 19.000 | 46.000 | 20.000 | 66.000 | True |
| 2 | 8 | customer | 195.341 | 46.000 | 20.000 | 66.000 | 17.000 | 11.000 | 13.000 | 4.000 | 16.000 | 35.000 | 51.000 | True |
| 3 | 5 | customer | 226.859 | 16.000 | 35.000 | 51.000 | 16.000 | 9.000 | 0.000 | 0.000 | 0.000 | 44.000 | 44.000 | True |
| 4 | 4 | warehouse | 241.409 | 0.000 | 44.000 | 44.000 | 0.000 | 0.000 | 0.000 | 0.000 | 0.000 | 44.000 | 44.000 | True |

## Drone Load Timeline
| sortie_id | drone_id | event | node | route_leg | van_position | time | delivery_before | pickup_before | payload_before | delivered | picked_up | delivery_after | pickup_after | payload_after | energy_increment | cumulative_energy | capacity_feasible | battery_feasible |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | drone_0 | launch | 3 |  | 0 | 106.349 | 20.000 | 0.000 | 20.000 | 0.000 | 0.000 | 20.000 | 0.000 | 20.000 | 0.000 | 0.000 | True | True |
| 1 | drone_0 | serve_customer | 9 | 3->9 |  | 114.722 | 20.000 | 0.000 | 20.000 | 11.000 | 18.000 | 9.000 | 18.000 | 27.000 | 1.769 | 1.769 | True | True |
| 1 | drone_0 | serve_customer | 10 | 9->10 |  | 132.283 | 9.000 | 18.000 | 27.000 | 9.000 | 1.000 | 0.000 | 19.000 | 19.000 | 4.736 | 6.505 | True | True |
| 1 | drone_0 | recovery | 7 | 10->7 | 1 | 150.539 | 0.000 | 19.000 | 19.000 | 0.000 | 0.000 | 0.000 | 19.000 | 19.000 | 1.840 | 8.345 | True | True |
| 2 | drone_0 | launch | 8 |  | 2 | 195.341 | 13.000 | 0.000 | 13.000 | 0.000 | 0.000 | 13.000 | 0.000 | 13.000 | 0.000 | 0.000 | True | True |
| 2 | drone_0 | serve_customer | 6 | 8->6 |  | 199.635 | 13.000 | 0.000 | 13.000 | 13.000 | 4.000 | 0.000 | 4.000 | 4.000 | 0.657 | 0.657 | True | True |
| 2 | drone_0 | recovery | 8 | 6->8 | 2 | 203.930 | 0.000 | 4.000 | 4.000 | 0.000 | 0.000 | 0.000 | 4.000 | 4.000 | 0.335 | 0.992 | True | True |

## Drone Recovery Load Summary
| sortie_id | drone_id | recovery_node | recovery_position | recovery_time | recovery_delivery_load | recovery_pickup_load | recovery_total_payload | transferred_to_van |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | drone_0 | 7 | 1 | 150.539 | 0.000 | 19.000 | 19.000 | True |
| 2 | drone_0 | 8 | 2 | 203.930 | 0.000 | 4.000 | 4.000 | True |

## Physical Drone Routes
- physical_drone_0: 3 -> 9 -> 10 -> 7 -> 8 -> 6 -> 8

