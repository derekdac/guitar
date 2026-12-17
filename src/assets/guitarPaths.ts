/**
 * Normalized SVG path geometry in a 800x1100 viewBox.
 * Centerline X = 400. Neck pocket joins body around Y = 472.
 */

export const STRAT_BODY_PATH = `
  M 366 472
  C 350 468, 330 432, 314 398
  C 300 370, 272 374, 270 404
  C 268 446, 294 494, 294 544
  C 294 590, 266 626, 238 666
  C 192 732, 182 820, 212 898
  C 242 974, 314 998, 400 998
  C 486 998, 558 972, 588 896
  C 618 820, 608 730, 562 666
  C 534 626, 504 594, 504 546
  C 504 504, 526 472, 524 446
  C 522 424, 496 420, 480 444
  C 464 468, 446 472, 434 472
  Z
`;

export const TELE_BODY_PATH = `
  M 366 472
  C 344 468, 326 446, 298 444
  C 254 440, 224 478, 222 536
  C 220 598, 250 634, 232 688
  C 202 764, 198 852, 234 918
  C 268 978, 330 996, 400 996
  C 478 996, 542 974, 574 912
  C 608 844, 598 746, 554 676
  C 528 636, 502 604, 502 562
  C 502 528, 526 512, 524 492
  C 522 472, 492 472, 472 498
  C 454 522, 442 472, 434 472
  Z
`;

export const TELE_FHOLE_PATH = `
  M 284 584
  C 272 586, 268 602, 276 614
  C 282 622, 272 648, 260 668
  C 246 694, 236 728, 246 744
  C 254 756, 270 748, 268 732
  C 266 718, 276 692, 290 666
  C 304 640, 308 604, 298 590
  C 294 584, 288 583, 284 584
  Z
`;

/**
 * Standard 11-hole Stratocaster pickguard outer silhouette.
 * Wraps neck end (366..434, Y=474), sweeps around upper horn & lower bout.
 */
export const STRAT_PICKGUARD_PATH = `
  M 366 474
  L 366 502
  L 434 502
  L 434 474
  C 450 474, 464 484, 474 504
  C 484 526, 478 564, 474 606
  C 470 656, 504 700, 524 754
  C 542 802, 534 868, 496 896
  C 464 918, 404 904, 360 882
  C 314 858, 264 818, 248 762
  C 232 706, 258 648, 292 606
  C 320 572, 326 520, 320 486
  C 316 462, 336 456, 366 474
  Z
`;

/**
 * Standard 8-hole Telecaster SS pickguard.
 * Fits around neck pickup and terminates cleanly before ashtray bridge & control plate.
 */
export const TELE_SS_PICKGUARD_PATH = `
  M 366 474
  L 366 502
  L 434 502
  L 434 474
  C 454 478, 466 504, 464 548
  C 462 598, 466 648, 456 672
  L 346 672
  C 324 672, 284 696, 268 680
  C 248 660, 252 598, 266 544
  C 278 498, 306 468, 336 468
  C 350 468, 358 472, 366 474
  Z
`;

/**
 * 72 Telecaster Deluxe large pickguard (covers dual Wide-Range HH + 4 knobs + upper toggle).
 */
export const TELE_DELUXE_PICKGUARD_PATH = `
  M 366 474
  L 366 502
  L 434 502
  L 434 474
  C 456 480, 470 512, 468 558
  C 466 610, 474 654, 496 694
  C 526 748, 542 824, 514 878
  C 492 920, 444 926, 396 908
  C 354 892, 336 840, 332 778
  C 328 718, 292 686, 264 662
  C 242 642, 244 574, 262 518
  C 276 476, 304 458, 334 462
  C 348 464, 358 470, 366 474
  Z
`;

/**
 * 72 Telecaster Thinline sweeping pickguard (leaves bass-side f-hole open).
 */
export const TELE_THINLINE_PICKGUARD_PATH = `
  M 366 474
  L 366 502
  L 434 502
  L 434 474
  C 456 482, 468 518, 466 568
  C 464 622, 482 668, 506 714
  C 530 760, 536 832, 504 876
  C 478 912, 428 914, 384 892
  C 346 872, 332 818, 334 756
  C 336 698, 336 626, 334 562
  C 332 514, 344 480, 366 474
  Z
`;

export const STRAT_SCREW_HOLES: Array<[number, number]> = [
  [330, 482],
  [316, 548],
  [272, 636],
  [254, 728],
  [274, 804],
  [334, 862],
  [410, 894],
  [486, 892],
  [522, 816],
  [482, 686],
  [466, 520],
];

export const TELE_SS_SCREW_HOLES: Array<[number, number]> = [
  [324, 480],
  [284, 518],
  [264, 594],
  [274, 666],
  [342, 662],
  [448, 662],
  [456, 578],
  [448, 492],
];

export const TELE_DELUXE_SCREW_HOLES: Array<[number, number]> = [
  [324, 476],
  [276, 514],
  [256, 596],
  [292, 668],
  [342, 742],
  [352, 838],
  [412, 902],
  [496, 888],
  [518, 796],
  [482, 692],
  [458, 566],
  [448, 492],
];
