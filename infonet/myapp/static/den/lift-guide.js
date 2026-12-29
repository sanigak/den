// DOC: workouts#form-guides
(() => {
    'use strict';
    const {sin, cos, hypot, sqrt, PI, min, max} = Math;
    const rad = degrees => degrees * PI / 180;
    const clamp = x => min(1, max(0, x));
    const mix = (a, b, t) => a + (b - a) * t;
    const shift = (p, x, y, z) => [p[0] + x, p[1] + y, p[2] + z];
    const add = (p, q, scale = 1) => p.map((v, i) => v + q[i] * scale);
    const between = (p, q, t) => p.map((v, i) => mix(v, q[i], t));
    const dot = (a, b) => a.reduce((n, v, i) => n + v * b[i], 0);
    const unit = p => p.map(v => v / (hypot(...p) || 1));
    const arc = (p, angle, length) => shift(p, 0, length * cos(rad(angle)), length * sin(rad(angle)));

    // Intersect limb-length spheres in the plane of the requested bend.
    function joint(a, b, pole, upper, lower) {
        const line = add(b, a, -1);
        const axis = unit(line);
        const bend = unit(add(pole, axis, -dot(pole, axis)));
        const d = min(upper + lower, max(.01, hypot(...line)));
        const along = (d * d + upper * upper - lower * lower) / (2 * d);
        return add(add(a, axis, along), bend, sqrt(max(0, upper * upper - along * along)));
    }

    function pose(key, t) {
        const is = (...keys) => keys.includes(key);
        const parts = [];
        function tube(a, b, radius, color, end = radius, bias = 0) {
            parts.push({a, b, radius, color, end, bias});
        }
        const ball = (p, r, color, bias = 0) => tube(p, p, r, color, r, bias);
        const pad = (a, b, r = .06) => tube(a, b, r, 'pad');
        const steel = (a, b, r = .025) => tube(a, b, r, 'steel');
        const cross = (p, w, r, c) => tube(shift(p, -w, 0, 0), shift(p, w, 0, 0), r, c);
        function pulley(a, b) {
            tube(a, b, .008, 'iron', .008, -.09);
            ball(b, .045, 'steel');
            ball(b, .022, 'iron', .012);
        }
        function barbell(center, size = .16) {
            cross(center, .91, .018, 'iron');
            for (const side of [-1, 1]) {
                const axle = shift(center, side * .765, 0, 0);
                parts.push({a: axle, b: shift(axle, .05 * side, 0, 0), radius: size,
                            end: size, color: 'plate', bias: 0});
            }
        }
        function dumbbell(p, rotation = 0) {
            const axis = [cos(rad(rotation)), 0, sin(rad(rotation))];
            tube(add(p, axis, -.12), add(p, axis, .12), .017, 'iron');
            for (const side of [-1, 1]) {
                const x = add(p, axis, side * .09);
                tube(x, add(x, axis, side * .04), .067, 'iron');
                ball(add(x, axis, side * .05), .03, 'accent', .01);
            }
        }
        function support(p) {
            const foot = [p[0], .04, p[2]];
            steel(p, foot, .035);
            cross(foot, .22, .028, 'steel');
        }

        const flat = is('bench', 'db_bench', 'close_bench', 'incline', 'incline_bar', 'decline', 'lying_triceps');
        const squat = is('squat', 'front_squat', 'goblet', 'hack');
        const hinge = is('deadlift', 'rdl', 'db_rdl', 'pull_through', 'bar_row', 'reverse_fly', 'single_row');
        const sitting = is('chest', 'fly', 'row', 'machine_row', 'pulldown', 'neutral', 'db_press',
            'machine_press', 'rear', 'arnold', 'dip', 'incline_curl', 'preacher', 'abs',
            'abduction', 'curl_leg', 'extension', 'seated_calf', 'leg_press');
        const thrust = is('thrust', 'glute');
        const crouch = is('deadlift') ? 1 - t : is('bar_row', 'reverse_fly', 'single_row') ? 1 : t;
        const raise = is('calf', 'seated_calf') ? .085 * t : 0;
        const shrug = is('shrug', 'cable_shrug', 'bar_shrug') ? .085 * t : 0;
        let hip = [0, .96 + raise, 0], lean = 0;
        if (squat) {
            lean = t * (is('front_squat', 'goblet') ? 21 : 33);
            hip = [0, .96 - .495 * t, -.545 * sin(rad(lean))];
            if (is('hack')) {
                lean = -27;
                hip = [0, 1.02 - .48 * t, -.21 + .245 * t];
                const base = [0, .235, -.047];
                pad(base, arc(base, -27, 1.53), .055);
                pad(shift(hip, 0, -.04, -.14), arc(shift(hip, 0, -.04, -.14), -27, .68), .088);
                steel([0, .055, .13], [0, .18, .57], .045);
                cross([0, .125, .395], .25, .045, 'steel');
            }
        } else if (hinge) {
            const deep = is('deadlift');
            lean = (deep ? 61 : is('single_row', 'reverse_fly') ? 70 : is('rdl', 'db_rdl') ? 64 : 57) * crouch;
            hip = [0, .96 - (deep ? .36 : .126) * crouch, -(deep ? .376 : .356) * crouch];
        } else if (is('split', 'lunge')) {
            const step = is('lunge') ? clamp(t * 3.6) : 1;
            hip = [0, .96 - .12 * step - .35 * t, -.26 * step];
            lean = 9 * t;
        } else if (flat || sitting) {
            lean = flat ? is('incline', 'incline_bar') ? -60 : is('decline') ? -101 : -90 :
                is('incline_curl') ? -31 : is('leg_press') ? -47 : is('pulldown', 'neutral') ? -10 :
                is('abs') ? 23 * t : is('chest', 'machine_press', 'db_press', 'arnold') ? -7 : 0;
            hip = [0, is('decline') ? .67 : .545, 0];
            const seat = [0, hip[1] - .135, 0];
            pad(shift(seat, 0, 0, -.06), shift(seat, 0, 0, .22));
            support(shift(seat, 0, 0, .1));
            if (flat || is('chest', 'machine_press', 'db_press', 'arnold', 'incline_curl',
                    'abs', 'curl_leg', 'abduction', 'extension', 'leg_press', 'dip')) {
                const base = arc(hip, lean - 90, .158);
                const top = arc(base, is('abs') ? 0 : lean, flat ? .84 : .60);
                pad(base, top);
                if (flat) support(arc(base, lean, .54));
            }
        } else if (thrust) {
            const pivot = [0, .56, -.43];
            lean = -54 - 36 * t;
            hip = arc(pivot, lean, -.54);
            cross([0, .397, -.43], .4, .066, 'pad');
            support([0, .397, -.43]);
        } else if (is('db_row')) {
            hip = [0, .785, 0];
            lean = 55;
            const base = [0, .64, .1];
            pad(base, arc(base, lean, .61));
            support(arc(base, lean, .3));
        } else if (is('lying_curl')) {
            hip = [0, .645, 0];
            lean = 90;
            pad([0, .47, -.4], [0, .47, .66]);
            support([0, .47, .1]);
        } else if (is('crunch')) {
            hip = [0, .522, 0];
            lean = 10 + 37 * t;
        } else if (is('straight_pull', 'pushdown', 'bar_pushdown', 'low_fly')) lean = 12;

        const flex = is('abs', 'crunch') ? 37 * t : 0;
        const waist = arc(hip, lean, .235);
        const chest = arc(waist, lean + flex, .30);
        const head = arc(chest, lean + flex, .218);
        const neck = arc(chest, lean + flex, .115);
        tube(hip, waist, .124, 'shirt', .122);
        tube(waist, chest, .124, 'shirt', .161);
        cross(hip, .08, .098, 'shorts');
        tube(chest, neck, .065, 'skin', .056, -.02);
        const face = shift(head, 0, 0, is('ohp') ? -.046 * (1 - t) : 0);
        const gaze = thrust ? -40 : squat ? lean * .56 : lean + flex;
        tube(arc(face, gaze, -.035), arc(face, gaze, .033), .083, 'skin', .094);
        tube(arc(face, gaze, .062), arc(arc(face, gaze, .025), gaze - 90, .043), .088, 'hair', .065);
        ball(arc(face, gaze, .083), .078, 'hair', .042);
        ball(arc(face, gaze + 90, .086), .022, 'skin');
        if (is('single_row')) {
            pad([.17, .485, .29], [.17, .485, .699]);
            support([.17, .485, .457]);
        }
        if (is('thrust')) barbell(shift(hip, 0, .115, 0));
        if (is('glute')) cross(shift(hip, 0, .12, 0), .31, .055, 'pad');
        for (const side of [-1, 1]) {
            const S = (p, x, y, z) => shift(p, side * x, y, z);
            const thigh = S(hip, .102, 0, 0);
            let foot = [side * .15, .085 + raise, .01];
            let toe;
            let knee;
            if (squat) {
                foot = [side * .205, is('hack') ? .21 : .085, is('hack') ? .35 : is('squat') ? -.116 : .044];
            } else if (is('lunge', 'split')) {
                const step = is('lunge') ? clamp(t * 3.6) : 1;
                if (side === 1) foot = [.145, .085 + .114 * step + .09 * sin(PI * step), -.88 * step];
            } else if (is('leg_press')) {
                foot = S(hip, .165, .572 - .22 * t, .651 - .22 * t);
                if (side === 1) {
                    const plate = shift(foot, 0, .094, .094);
                    pad(shift(plate, 0, -.18, .18), shift(plate, 0, .18, -.18), .041);
                    cross(plate, .25, .048, 'pad');
                    steel([.31, .74, .247], [.31, 1.465, .972]);
                }
            } else if (flat) {
                foot = [side * .272, .085, .371];
                if (is('decline')) {
                    foot = [side * .157, .427, .54];
                    cross(shift(foot, 0, .025, .077), .245, .046, 'pad');
                    steel([0, .43, .617], [0, .71, .25]);
                }
            } else if (sitting) {
                const spread = is('abduction') ? rad(6 + 47 * t) : 0;
                knee = S(thigh, .445 * sin(spread), -.012 + raise, .445 * cos(spread));
                const shin = is('extension') ? 175 - 83 * t : is('curl_leg') ? 96 + 101 * t :
                    is('row') ? 122 : 180;
                foot = arc(knee, shin, .447);
                if (is('extension', 'curl_leg')) {
                    const roll = shift(between(knee, foot, .84), 0, is('curl_leg') ? -.052 : .05,
                        is('curl_leg') ? -.066 : .065);
                    cross(roll, .205, .048, 'pad');
                    steel(shift(knee, .235, 0, 0), shift(roll, .235, 0, 0));
                }
                if (is('seated_calf')) cross(shift(knee, 0, .11, -.065), .245, .045, 'pad');
                if (is('abduction')) ball(S(knee, .10, .015, -.045), .068, 'pad');
                if (is('row')) pad(shift(foot, 0, -.08, .08), shift(foot, 0, .16, .17), .028);
                if (is('neutral', 'pulldown')) cross(shift(knee, 0, .102, -.115), .23, .041, 'pad');
            } else if (is('lying_curl', 'crunch')) {
                knee = is('crunch') ? S(thigh, 0, -.44, .045) : S(thigh, 0, -.03, -.44);
                foot = arc(knee, is('crunch') ? -90 : -86 + 98 * t, .434);
                if (is('lying_curl')) cross(arc(between(knee, foot, .85), 7 + t * 98, .085), .21, .044, 'pad');
            } else if (thrust) foot = [side * .161, .085, .57];
            else if (is('db_row')) foot = [side * .20, .085, -.43];
            else if (is('overhead', 'high_fly', 'low_fly')) foot[2] = side * .205;

            const direction = is('leg_press') ? [side * .2, 1, -.8] : [side * (squat ? .31 : .085), .14, 1];
            knee ||= joint(thigh, foot, direction, .445, .438);
            toe = shift(foot, side * .032, -.04 - raise, .15);
            if (is('split', 'lunge') && side === 1) toe = shift(foot, 0, -.04 - (foot[1] - .085) * .95, .096);
            if (is('calf', 'seated_calf')) {
                toe = shift(foot, 0, -.04 - raise, .16 - .043 * t);
                cross([0, -.026, is('calf') ? .153 : .595], .25, .03, 'pad');
            }
            if (is('leg_press')) toe = shift(foot, 0, .115, -.087);
            if (is('db_row')) toe = shift(foot, 0, -.038, .152);
            if (is('lying_curl', 'crunch')) toe = arc(foot, is('crunch') ? -120 : -169 + 98 * t, .128);
            if (is('extension', 'curl_leg')) toe = arc(foot, is('extension') ? 86 - 83 * t : 6 + 101 * t, .142);
            tube(thigh, knee, .092, 'shorts', .058);
            tube(between(thigh, knee, .60), knee, .066, 'skin', .056, .002);
            tube(knee, foot, .061, 'skin', .033);
            tube(between(knee, foot, .75), foot, .044, 'sock', .039);
            tube(foot, toe, .05, 'shoe', .044);
            tube(shift(foot, 0, -.035, 0), shift(toe, 0, -.028, 0), .018, 'accent');

            const shoulder = S(chest, .199, shrug, 0);
            const grip = (x, y, z) => S(chest, x, y, z);
            let hand = shift(shoulder, side * .087, -.615, .06);
            let elbow, pole = [side * .2, -.6, -1], load = '', turn = 90;
            const single = side === -1;
            tube(chest, shoulder, .137, 'shirt', .079);
            if (squat) {
                if (is('squat', 'hack')) {
                    const bar = arc(chest, lean - 90, .072);
                    hand = S(bar, .356, .055, 0);
                    pole = [side * .4, -1, -.9];
                    if (single && is('squat')) barbell([0, hand[1], hand[2]]);
                    if (is('hack')) {
                        pad(grip(.17, .083, -.079), grip(.17, .083, .121), .05);
                        hand = grip(.247, .062, .147);
                    }
                } else if (is('front_squat')) {
                    hand = grip(.242, .05, .105);
                    elbow = grip(.231, -.022, .302);
                    if (single) barbell([0, hand[1], hand[2]]);
                } else {
                    hand = grip(.068, .01, .22);
                    pole = [side * .25, -1, .31];
                    if (single) {
                        const bell = grip(0, -.097, .226);
                        steel(shift(bell, 0, -.13, 0), shift(bell, 0, .13, 0));
                        cross(shift(bell, 0, -.107, 0), .075, .044, 'iron');
                        cross(shift(bell, 0, .091, 0), .075, .046, 'iron');
                    }
                }
            } else if (is('deadlift', 'rdl', 'db_rdl')) {
                hand = [side * .236, chest[1] - .62, .14 - .014 * crouch];
                if (is('db_rdl')) { load = 'db'; turn = 28; }
                else if (single) barbell([0, hand[1], hand[2]], .225);
            } else if (is('pull_through')) {
                hand = S(hip, .06, -.091 - .292 * t, .184 - .35 * t);
                const rope = [0, hand[1] - .065, hand[2] - .136];
                tube(hand, rope, .017, 'iron');
                if (single) pulley(rope, [0, .12, -1.1]);
            } else if (is('lunge', 'split', 'shrug', 'bar_shrug', 'cable_shrug')) {
                if (is('bar_shrug', 'cable_shrug')) {
                    hand = S(shoulder, .041, -.6, .15);
                    if (single) {
                        const mid = [0, hand[1], hand[2]];
                        if (is('bar_shrug')) barbell(mid);
                        else { cross(mid, .31, .018, 'iron'); pulley(mid, [0, .1, .47]); }
                    }
                } else load = 'db';
            } else if (thrust) {
                hand = S(hip, .259, .113, .01);
                pole = [side * .85, -.75, 0];
            } else if (flat && !is('lying_triceps')) {
                const narrow = is('close_bench');
                const db = is('incline', 'db_bench');
                const distance = is('incline', 'incline_bar') ? .235 : .176;
                const forward = is('incline', 'incline_bar') ? .151 : .193;
                hand = grip(narrow ? .226 : db ? mix(.167, .45, t) : .366,
                    mix(db || narrow ? .623 : .603, distance, t), forward * t);
                pole = [side * (narrow ? .1 : .85), -1, .89];
                if (db) { load = 'db'; turn = 19 * side; }
                else if (single) barbell([0, hand[1], hand[2]], .132);
            } else if (is('chest', 'dip')) {
                hand = is('dip') ? grip(.30, -.288 - .32 * t, .131) : grip(.33 - .084 * t, -.107, .17 + .42 * t);
                pole = [side * .55, -.55, -1];
                tube(S(hand, -.064, 0, 0), S(hand, .077, 0, 0), .023, 'iron');
                steel(S(hand, .077, 0, 0), grip(.46, -.61, .345));
            } else if (is('fly', 'rear', 'reverse_fly', 'cable_rear', 'low_fly', 'high_fly', 'lateral')) {
                const one = is('cable_rear', 'low_fly', 'high_fly');
                const angle = rad(is('fly') ? 8 + 96 * t : is('rear') ? 99 - 93 * t :
                    is('cable_rear') ? 131 - 125 * t : is('high_fly','low_fly') ? 10 + 119 * t : 81 - 79 * t);
                const tilt = rad(is('high_fly') ? -45 + 51 * t : is('low_fly') ? 14 - 57 * t : 0);
                if (!one || single) {
                    if (is('lateral','reverse_fly')) {
                        const bent = is('reverse_fly');
                        hand = S(shoulder, .61 * cos(angle), -.61 * sin(angle), .102);
                        if (bent) hand = shift(hand, 0, -.05, -.13);
                        pole = [side, .2, -1];
                        load = 'db';
                    } else {
                        hand = S(shoulder, .595 * cos(angle) * cos(tilt), .595 * sin(tilt) - .035,
                            .595 * sin(angle) * cos(tilt));
                        pole = [side, -.5, -1];
                        if (one) {
                            const mount = is('cable_rear') ? [1.05, 1.50, .48] :
                                [-1.04, is('low_fly') ? 1.97 : .10, -.167];
                            pulley(hand, mount);
                        } else {
                            tube(shift(hand, 0, -.072, 0), shift(hand, 0, .09, 0), .021, 'iron');
                            steel(shift(hand, 0, .09, 0), shift(hand, 0, .49, 0));
                            steel(shift(hand, 0, .49, 0), grip(.17, .45, .016));
                            if (is('rear')) pad([0, .615, .157], [0, 1.00, .157]);
                        }
                    }
                }
            } else if (is('row', 'machine_row', 'bar_row', 'db_row', 'single_row')) {
                const bent = is('bar_row','db_row','single_row');
                if (bent) {
                    const finish = S(hip, is('bar_row') ? .304 : .316, .075, .181);
                    hand = between(shift(shoulder, side * .061, -.619, 0), finish, t);
                    pole = [side * .25, .5, -1];
                    if (is('bar_row')) {
                        if (single) barbell([0, hand[1], hand[2]]);
                    } else if (is('single_row') && !single) {
                        hand = [.174, .58, .468];
                        pole = [1, 0, -1];
                    } else load = 'db';
                } else {
                    hand = grip(is('row') ? .096 : .305, -.136 - .112 * t, .587 - .429 * t);
                    pole = [side * .42, -.8, -1];
                    tube(shift(hand, 0, -.068, 0), shift(hand, 0, .068, 0), .024, 'iron');
                    if (is('row')) {
                        const end = [0, hand[1], hand[2] + .08];
                        steel(hand, end);
                        if (single) pulley(end, [0, .38, 1.13]);
                    } else {
                        pad([0, .65, .175], [0, 1.01, .175]);
                        steel(shift(hand, 0, -.068, 0), [.378 * side, .08, .624]);
                    }
                }
            } else if (is('pulldown','neutral')) {
                const wide = is('pulldown');
                hand = grip(wide ? .379 : .163, .57 - .645 * t, .161 + .068 * t);
                pole = [side * (wide ? 1 : .25), -.81, -.34];
                const middle = [0, hand[1], hand[2]];
                if (single) {
                    pulley(middle, [0, 1.96, .11]);
                    cross(middle, wide ? .45 : .163, .017, 'iron');
                }
                if (!wide) tube(shift(hand, 0, 0, -.08), shift(hand, 0, 0, .08), .023, 'iron');
            } else if (is('ohp','db_press','machine_press','arnold')) {
                const bar = is('ohp'), twist = is('arnold');
                hand = grip(bar ? .265 : mix(twist ? .107 : .436, .174, t),
                    .069 + .548 * t, (twist ? .298 : bar ? .171 : .139) * (1 - t * t));
                pole = [side * (twist ? 1.7 * t : bar ? .25 : 1.21), -.79, twist ? .8 - t : .08];
                if (bar) {
                    if (single) barbell([0, hand[1], hand[2]]);
                } else if (is('machine_press')) {
                    cross(hand, .077, .023, 'iron');
                    steel(S(hand, .077, 0, 0), grip(.477, .17, -.356));
                } else { load = 'db'; turn = twist ? side * 180 * t : 0; }
            } else if (is('face', 'pallof')) {
                const press = is('pallof');
                hand = press ? grip(.044, -.11, .175 + .413 * t) : grip(.08 + .156 * t, .175 * t, .603 - .47 * t);
                pole = [side * (press ? .3 : 1.3), -1, -.72];
                const end = press ? [0, hand[1], hand[2]] : [0, hand[1], hand[2] + .223];
                tube(hand, end, .017, 'iron');
                if (single) pulley(end, press ? [1.02, 1.39, .314] : [0, 1.71, 1.12]);
            } else if (is('pushdown', 'bar_pushdown', 'overhead', 'lying_triceps')) {
                if (is('lying_triceps')) {
                    elbow = grip(.203, .298, -.055);
                    hand = arc(elbow, -9 - 108 * t, .319);
                    load = 'db';
                } else if (is('overhead')) {
                    elbow = grip(.171, .291, .075);
                    hand = arc(elbow, -120 + 125 * t, .32);
                } else {
                    elbow = grip(.207, -.30, .01);
                    hand = arc(elbow, 67 + 105 * t, .319);
                    if (is('pushdown')) hand[0] = side * (.11 + .114 * t);
                }
                if (!load) {
                    const end = [0, hand[1] + (is('overhead') ? -.21 : is('pushdown') ? .21 : 0),
                        hand[2] + (is('overhead') ? -.29 : is('pushdown') ? .179 : 0)];
                    if (is('bar_pushdown')) cross(end, .28, .016, 'iron');
                    else tube(hand, end, .016, 'iron');
                    if (single) pulley(end, is('overhead') ? [0, .11, -.759] : [0, 2.09, .624]);
                }
            } else if (is('curl', 'hammer', 'incline_curl', 'rope_curl', 'cable_curl', 'preacher')) {
                const machine = is('preacher');
                elbow = arc(S(shoulder, is('incline_curl') ? .071 : .02, 0, 0), machine ? 135 : 174, .302);
                hand = arc(elbow, (machine ? 125 : 166) - (machine ? 111 : 128) * t, .319);
                if (machine) {
                    pad(shift(elbow, 0, -.084, -.042), shift(shoulder, 0, -.128, -.055));
                    cross(hand, .073, .016, 'iron');
                    steel(shift(hand, side * .07, 0, 0), shift(elbow, side * .114, 0, 0));
                } else if (is('rope_curl', 'cable_curl')) {
                    const mid = [0, hand[1] - (is('rope_curl') ? .16 : 0), hand[2]];
                    if (is('rope_curl')) tube(hand, mid, .02, 'iron');
                    else cross(mid, .28, .016, 'iron');
                    if (single) pulley(mid, [0, .096, .496]);
                } else { load = 'db'; turn = is('hammer') ? 90 : 0; }
            } else if (is('straight_pull')) {
                hand = arc(shoulder, 60 + 110 * t, .614);
                if (single) {
                    const mid = [0, hand[1], hand[2]];
                    cross(mid, .28, .016, 'iron');
                    pulley(mid, [0, 2.139, 1.10]);
                }
            } else if (is('crunch','abs')) {
                hand = is('crunch') ? S(face, .128, 0, 0) : grip(.151, .005, .204);
                pole = [side * .35, -.8, .92];
                if (is('crunch')) {
                    const top = shift(face, 0, .17, .081);
                    tube(hand, top, .017, 'iron');
                    if (single) pulley(top, [0, 1.68, .78]);
                } else cross(shift(chest, 0, -.02, .191), .255, .048, 'pad');
            } else if (is('calf')) {
                pad(grip(.163, .084, -.126), grip(.163, .084, .15), .054);
                hand = grip(.23, .023, .151);
                steel(grip(.17, .084, -.126), [.17 * side, .095, -.25]);
            } else {
                hand = is('leg_press') ? S(hip, .27, -.058, .135) : S(hip, .27, -.038, .104);
                tube(shift(hand, 0, 0, -.062), shift(hand, 0, 0, .064), .023, 'iron');
            }
            elbow ||= joint(shoulder, hand, pole, .304, .324);
            tube(shoulder, elbow, .067, 'skin', .042);
            tube(shoulder, between(shoulder, elbow, .37), .079, 'shirt', .067, .004);
            tube(elbow, hand, .051, 'skin', .032);
            tube(between(elbow, hand, .79), between(elbow, hand, .86), .041, 'accent', .039, .004);
            ball(hand, .047, 'skin', .014);
            if (load === 'db') dumbbell(hand, turn);
        }
        return parts;
    }

    const rearView = new Set(['rear', 'reverse_fly', 'cable_rear', 'pull_through', 'db_row', 'bar_row',
        'shrug', 'bar_shrug', 'cable_shrug', 'machine_row', 'single_row', 'pulldown', 'neutral']);
    const colors = {
        skin: ['#aa573a', '#f6b384', '#d68054'],
        shirt: ['#0e4a43', '#389681', '#196858'],
        shorts: ['#182737', '#485673', '#273649'],
        shoe: ['#182737', '#45516a', '#25354a'],
        sock: ['#adc6bd', '#ffffff', '#e9f0e8'],
        hair: ['#271d24', '#54332b', '#372321'],
        pad: ['#4f625e', '#859c94', '#667e76'],
        steel: ['#869c99', '#dae6e0', '#91a6a1'],
        iron: ['#172331', '#536378', '#263644'],
        accent: ['#d76629', '#ffcb78', '#ed833c']
    };
    function view(canvas, key, second) {
        const ctx = canvas.getContext('2d');
        const back = rearView.has(key);
        const lying = ['bench','close_bench','decline','incline','incline_bar','db_bench','lying_triceps'].includes(key);
        const angle = rad(second ? (lying ? 113 : 77) : lying ? 9 :
            back ? 154 : key === 'incline_curl' ? 5 : 24);
        const tilt = rad(lying ? (second ? 12 : 53) : second ? 6 : 12);
        const project = ([x, y, z]) => {
            const depth = z * cos(angle) - x * sin(angle);
            return [x * cos(angle) + z * sin(angle), -y * cos(tilt) + depth * sin(tilt),
                    depth * cos(tilt) + y * sin(tilt)];
        };
        let left = Infinity, right = -Infinity, top = Infinity, bottom = -Infinity;
        for (let i = 0; i <= 12; i++) {
            for (const part of pose(key, i / 12)) {
                for (const p of [part.a, part.b]) {
                    const [x, y] = project(p);
                    left = min(left, x - part.radius);
                    right = max(right, x + part.radius);
                    top = min(top, y - part.radius);
                    bottom = max(bottom, y + part.radius);
                }
            }
        }
        const zoom = min(756 / (right - left), 555 / (bottom - top));
        const cx = 400 - (left + right) * zoom / 2, cy = 293 - (top + bottom) * zoom / 2;
        function disc(x, y, rx, ry, color) {
            ctx.fillStyle = color;
            ctx.beginPath();
            ctx.ellipse(x, y, rx, ry, 0, 0, 2 * PI);
            ctx.fill();
        }
        function draw(part) {
            const {a, b, radius: r, end, color} = part;
            const dx = b[0] - a[0], dy = b[1] - a[1];
            const length = hypot(dx, dy);
            ctx.save();
            ctx.translate(a[0], a[1]);
            ctx.rotate(Math.atan2(dy, dx));
            if (color === 'plate') {
                const width = r * sin(angle);
                disc(length, 0, width, r, '#243039');
                disc(0, 0, width, r, '#485763');
                disc(0, 0, width * .84, r * .84, '#283542');
                const outer = b[2] > a[2] ? length : 0;
                disc(outer, 0, width * .38, r * .38, '#627780');
                disc(outer, 0, width * .22, r * .22, '#ffbc6e');
            } else {
                const light = ctx.createLinearGradient(0, -r, 0, r);
                const [dark, bright, mid] = colors[color];
                light.addColorStop(0, mid);
                light.addColorStop(.27, bright);
                light.addColorStop(1, dark);
                ctx.fillStyle = light;
                ctx.beginPath();
                ctx.arc(0, 0, r, PI / 2, PI * 1.5);
                ctx.arc(length, 0, end, -PI / 2, PI / 2);
                ctx.closePath();
                ctx.fill();
            }
            ctx.restore();
        }
        return fraction => {
            const t = .5 - .5 * cos(2 * PI * fraction);
            ctx.clearRect(0, 0, 800, 600);
            ctx.save();
            ctx.translate(cx, cy);
            ctx.scale(zoom, zoom);
            disc((left + right) / 2, bottom - .013, (right - left) * .40, .048, '#193e3015');
            const parts = pose(key, t).map(part => {
                const a = project(part.a), b = project(part.b);
                return {...part, a, b, z: (a[2] + b[2]) * .5 + part.bias};
            });
            parts.sort((a, b) => a.z - b.z).forEach(draw);
            ctx.restore();
        };
    }

    function animate(page) {
        const canvas = page.querySelector('canvas');
        if (!canvas.getContext('2d')) return () => {};
        const demo = page.querySelector('.form-demo');
        const angles = Array.from(page.querySelectorAll('.form-views button'));
        const play = page.querySelector('[data-play]');
        const speed = page.querySelector('[data-speed]');
        const slider = page.querySelector('input[type=range]');
        const key = page.dataset.guide;
        const reduced = window.matchMedia('(prefers-reduced-motion: reduce)');
        const back = rearView.has(key);
        angles[0].textContent = back ? 'Rear angle' : 'Front angle';
        let draw = view(canvas, key, false);
        let frame, last, playing, slow = false, fraction = 0;
        function render() {
            slider.value = Math.round(fraction * 1000);
            draw(fraction);
        }
        function tick(time) {
            if (!playing) return;
            if (time - last >= 30) {
                fraction = (fraction + min(100, time - last) / (slow ? 9200 : 4600)) % 1;
                last = time;
                render();
            }
            frame = requestAnimationFrame(tick);
        }
        function run(start) {
            cancelAnimationFrame(frame);
            playing = start;
            play.textContent = playing ? 'Pause' : 'Play';
            last = performance.now();
            if (playing) frame = requestAnimationFrame(tick);
        }
        angles.forEach((button, index) => button.addEventListener('click', () => {
            angles.forEach(item => item.setAttribute('aria-pressed', String(button === item)));
            draw = view(canvas, key, index === 1);
            render();
        }));
        slider.addEventListener('input', () => {
            run(false);
            fraction = Number(slider.value) / 1000;
            render();
        });
        play.addEventListener('click', () => run(!playing));
        speed.addEventListener('click', () => {
            slow = !slow;
            speed.setAttribute('aria-pressed', String(slow));
        });
        const motion = () => { if (reduced.matches) run(false); };
        reduced.addEventListener('change', motion);
        demo.hidden = false;
        render();
        run(!reduced.matches);
        return () => {
            reduced.removeEventListener('change', motion);
            run(false);
        };
    }

    // Keep unsaved set inputs and the rest clock in the original document.
    const screen = document.getElementById('workout-screen');
    const standalone = document.querySelector('[data-guide]');
    if (standalone) animate(standalone);
    if (!screen) return;
    const title = document.title;
    let active, closeAnimation, opener, scroll, request;
    function restore() {
        if (!active) return;
        closeAnimation?.();
        active.remove();
        active = null;
        screen.hidden = false;
        document.title = title;
        opener?.focus({preventScroll: true});
        window.scrollTo(0, scroll);
    }
    async function openGuide(url, push) {
        request?.abort();
        const controller = new AbortController();
        request = controller;
        const timeout = setTimeout(() => controller.abort(), 10000);
        try {
            const response = await fetch(url, {signal: controller.signal});
            if (!response.ok) throw Error();
            const doc = new DOMParser().parseFromString(await response.text(), 'text/html');
            const page = doc.querySelector('[data-guide]');
            if (!page || request !== controller || screen.querySelector('[aria-busy=true]')) throw Error();
            if (push) history.pushState({guide: true}, '', url);
            scroll = window.scrollY;
            active = page;
            screen.after(page);
            screen.hidden = true;
            document.title = doc.title;
            page.querySelector('h1').focus({preventScroll: true});
            window.scrollTo(0, 0);
            closeAnimation = animate(page);
        } catch {
            if (request === controller && !active) {
                if (!push) history.back();
                const note = document.createElement('p');
                note.className = 'gym-note';
                note.setAttribute('role', 'alert');
                note.dataset.guideError = '1';
                note.textContent = 'Could not open the guide. Check your connection and try again.';
                const heading = opener?.closest('h2, h3');
                (heading || opener)?.after(note);
            }
        } finally {
            clearTimeout(timeout);
            if (request === controller) request = null;
        }
    }
    function cancel() {
        request?.abort();
        request = null;
    }
    document.addEventListener('click', event => {
        const link = event.target.closest('a');
        if (!link || event.defaultPrevented || event.button || event.metaKey || event.ctrlKey ||
            event.shiftKey || event.altKey) return;
        if (active && link.hasAttribute('data-return')) {
            event.preventDefault();
            history.back();
        } else if (link.hasAttribute('data-open-guide')) {
            event.preventDefault();
            if (screen.querySelector('[aria-busy=true]')) return;
            screen.querySelector('[data-guide-error]')?.remove();
            opener = link;
            openGuide(link.href, true);
        } else cancel();
    });
    document.addEventListener('submit', cancel, true);
    window.addEventListener('popstate', event => {
        cancel();
        if (event.state?.guide) openGuide(location.href, false);
        else restore();
    });
})();
