// The temple planner may only propose what the game accepts. Run by tests/test_temple.py, or: node --test tests/temple_rules.test.mjs
import test from 'node:test'
import assert from 'node:assert/strict'
import { afterRun, atlasRules, coord, eligible, options, paths, place, reachable, start, tile, turnCards } from '../temple/engine.mjs'
import { medallionRooms, offered as rooms } from '../temple/rooms.mjs'
import { calculatePlan } from '../temple/rush.mjs'
import { initial } from '../temple/state.mjs'
import { readRebuilt } from '../temple/capture-board.mjs'

const at = (name) => 'ABCDEFGHI'.indexOf(name[0]) + 9 * (name[1] - 1)
const card = (s) => { // 'armoury', 'armoury*2' (tier II), 'path15' (exits)
  const [, id, how, n] = /^([A-Za-z]+)([*]?)(\d*)$/.exec(s)
  return id === 'path' ? tile('path', 1, Number(n || 15)) : tile(id, how ? Number(n) : 1)
}
const layout = (s) => {
  const board = Array(81).fill(null)
  for (const part of s.split(' ')) { const [where, what] = part.split('='); board[at(where)] = card(what) }
  return board
}
const fits = (board, i, c) => {
  const active = reachable(board), near = options(board, active).get(i)
  return !!near && eligible(board, i, c, near, active)
}
const places = (board, c) => board.flatMap((there, i) => (!there && fits(board, i, c) ? [coord(i)] : [])).join(' ')

// every step in its order: the game takes it, and it is linked to the entrance afterwards
function follow(board, steps, cap = 3) {
  for (const [i, c] of steps) {
    assert.ok(fits(board, i, c), `${c.id} does not link at ${coord(i)}`)
    board = place(board, i, c, cap)
    assert.ok(reachable(board).has(i), `${c.id} at ${coord(i)} is cut off`)
  }
  return board
}

test('a Synthflesh Lab only links to a Garrison that is still tier I', () => {
  // the player's temple: the Armoury beside it had raised the Garrison to tier II
  const board = layout('E9=path E8=path E7=path E6=path E5=path E4=path F3=garrison*2 E3=armoury*2')
  assert.equal(fits(board, at('G3'), tile('synth')), false)
  assert.equal(fits(place(board, at('F4'), tile('path', 1, 10), 3), at('G3'), tile('synth')), false)
  const fresh = layout('E9=path E8=path E7=path E6=path E5=path E4=path F4=path F3=garrison')
  assert.equal(fits(fresh, at('G3'), tile('synth')), true)
})

test("that player's turn: no Lab from the medallion, and the Architect is reached with the hand alone", () => {
  const board = layout('A1=reward E1=commander I1=extraction E2=garrison*3 A3=reward E3=armoury F3=garrison*2 H3=architect I3=reward E4=path15 A5=extraction E5=path15 I5=extraction E6=path15 E7=path15 I7=gems A8=gems E8=path15 E9=path15')
  const hand = 'alchemy path10 golem armoury smithy spymaster'.split(' ').map(card), inventory = ['reroll', 'add:synth', 'reroll', 'add:generator', 'lock', 'upgrade']
  const plan = calculatePlan({ ...initial(), rush: true, phase: 'review', board, hand, inventory }), cards = turnCards(hand, inventory)
  const after = follow(board, plan.moves.map(({ index, i }) => [i, cards[index]]))
  assert.ok(plan.moves.every(({ index }) => index < hand.length))
  assert.ok(reachable(after).has(after.findIndex((c) => c?.id === 'architect')))
})

// Real consoles while a card is held: the game lights every tile where that card fits, and no other
const real = [
  ['synth', 'C1=garrison*2 D1=commander*2 I1=alchemy C2=commander*3 D2=garrison*4 E2=armoury G2=architect I2=armoury*2 A3=garrison*2 B3=commander*3 C3=garrison*2 E3=garrison*3 F3=commander*2 G3=garrison*4 H3=commander*3 I3=garrison*3 B4=garrison*2 E4=commander F4=alchemy*2 G4=armoury*2 B5=commander E5=golem*2 F5=thaumaturge G5=legion*4 C6=synth*2 D6=transcendent*3 E6=path15 F6=corruption*2 G6=spymaster*3 C7=surgeon*2 E7=path15 F7=generator G7=legion*4 H7=golem E8=path15 F8=golem*3 G8=armoury*2 H8=smithy*2 E9=path15', 'B7 D7 C8 D8 D9 F9'],
  ['synth', 'H1=tablets D3=smithy E3=armoury*2 H3=architect D4=commander*3 E4=garrison*3 C5=sacrifice D5=garrison*3 B6=garrison*2 C6=corruption*2 D6=path15 F6=legion*3 G6=armoury A7=garrison*2 B7=commander*3 C7=alchemy*2 D7=path11 E7=path15 F7=spymaster G7=legion*3 B8=garrison*3 C8=armoury*2 E8=path15 F8=golem*2 D9=generator E9=path15 F9=vault', 'E6 D8'],
  ['synth', 'B1=access D1=transcendent*2 E1=synth E2=path15 E3=path15 G3=architect E4=path13 E5=path13 E6=path15 E7=path15 E8=path15 E9=path15', 'D2 F2 D3 F3 D4 F4 D5 F5 D6 F6 D7 F7 D8 F8 D9 F9'],
  ['corruption', 'A1=reward G1=augments I1=extraction C2=architect D2=path10 E2=path12 A3=reward E3=path15 F3=transcendent*2 G3=synth E4=path15 A5=extraction E5=path15 I5=extraction E6=path15 F6=corruption G6=reward E7=path15 G7=tablets I7=gems A8=gems E8=path15 E9=path15', 'D1 E1 F2 D3 D4 F4 D5 F5 D6 D7 F7 D8 F8 D9 F9'],
  ['path10', 'G1=augments I1=extraction C2=architect E2=path12 A3=reward E3=path15 F3=transcendent*2 G3=synth E4=path15 A5=extraction E5=path15 I5=extraction E6=path15 G6=reward E7=path15 G7=tablets I7=gems A8=gems E8=path15 E9=path15', 'F2 D3 D4 F4 D5 F5 D6 D7 F7 D8 F8 D9 F9', 'D2 F6'], // two tiles were covered
]
test('a held card fits on exactly the tiles the game lights up', () => {
  for (const [held, board, lit, covered = ''] of real) {
    const fit = places(layout(board), card(held)).split(' ').filter((name) => !covered.includes(name))
    assert.equal(fit.join(' '), lit, held)
  }
})

test('no Path or Generator fits beside a Path that a run has rebuilt', () => {
  const board = layout('E1=smithy E2=armoury*2 E3=path5 C4=architect D4=garrison E4=path13 H4=gems E5=path7 E6=path5 E7=path15 E8=path5 E9=path15')
  for (const name of ['E3', 'E4', 'E6', 'E8']) board[at(name)].converted = true
  for (const c of ['path15', 'path14']) assert.equal(places(board, card(c)), 'D5 F5 D7 F7 D9 F9', c)
  assert.equal(places(board, tile('generator')), 'F5 D7 F7 D9 F9') // the Path at E5 has no exit towards D5
  assert.match(places(board, tile('armoury')), /D6 F6/) // a room is still welcome there
})

test('a held Path card shows which Paths were rebuilt', () => {
  const w = 1000, h = 700, geometry = { x: 500, y: 90, dx: 40, dy: 30 }
  const board = layout('E3=path5 E4=path13 E5=path7 E6=path5 E7=path15 E8=path5 E9=path15')
  const hand = { items: [tile('armoury'), tile('path', 1, 15)], positions: [{ x: 90, y: 100, size: 80 }, { x: 90, y: 220, size: 80 }] }
  const draw = (lit, held) => {
    const pixels = new Uint8ClampedArray(4 * w * h).fill(12)
    const diamond = (cx, cy, dx, dy, inner, rgb) => {
      for (let y = Math.floor(cy - dy); y <= cy + dy; y++) for (let x = Math.floor(cx - dx); x <= cx + dx; x++) {
        const d = Math.abs(x - cx) / dx + Math.abs(y - cy) / dy
        if (d >= inner && d <= 1) pixels.set(rgb, 4 * (y * w + x))
      }
    }
    for (const i of lit.split(' ').filter(Boolean).map(at)) diamond(geometry.x + ((i % 9) - Math.floor(i / 9)) * geometry.dx, geometry.y + ((i % 9) + Math.floor(i / 9)) * geometry.dy, 36, 27, 0, [24, 48, 14])
    const { x, y, size } = hand.positions[held]
    diamond(x, y, size * 0.64, size * 0.55, 0.58, [190, 140, 60])
    return { w, h, pixels }
  }
  const read = (lit, held = 1) => Object.entries(readRebuilt(draw(lit, held), geometry, board, hand)).filter(([, f]) => f.converted).map(([i]) => coord(Number(i))).join(' ')
  assert.equal(read('D5 F5 D7 F7 D9 F9'), 'E3 E4 E6 E8')
  assert.equal(read('E2 D3 F3 D4 F4 D5 F5 D6 F6 D7 F7 D8 F8 D9 F9'), '')
  assert.equal(read(''), '') // nothing lit: no card is really held, so nothing is known
  assert.equal(read('D5 F5 D7 F7 D9 F9', 0), '') // a room is held, that says nothing about Paths
})

test('random temples: every step links, this turn and later', () => {
  let seed = 20261231, steps = 0, later = 0
  const rnd = (n) => (seed = (seed * 48271) % 2147483647) % n
  for (let game = 0; game < 8; game++) {
    const mode = [{ rush: true }, { smithies: true }, {}, { atlasReady: true }][game % 4]
    const boss = [13, 24, 20, 25, 31, 40, 22][rnd(7)]
    let board = start()
    board[boss] = tile('architect')
    for (let k = 0; k < 5; k++) { const i = rnd(76); board[i] ??= tile(['reward', 'gems', 'extraction', 'tablets'][rnd(4)]) }
    for (let turn = 0; turn < 6; turn++) {
      const hand = Array.from({ length: 6 }, () => (rnd(3) ? tile(rooms[1 + rnd(rooms.length - 1)]) : tile('path', 1, paths[rnd(paths.length)])))
        .filter((c, n, all) => c.id !== 'sacrifice' || (all.findIndex((x) => x.id === 'sacrifice') === n && !board.some((x) => x?.id === 'sacrifice')))
      const inventory = Array.from({ length: rnd(4) }, () => 'add:' + medallionRooms[rnd(medallionRooms.length)])
      const state = { ...initial(), ...mode, phase: 'review', board, hand, inventory }
      const plan = calculatePlan(state), cards = turnCards(hand, inventory)
      const { cap } = atlasRules(state)
      follow(board, plan.moves.map(({ index, i }) => [i, cards[index]]), cap)
      steps += plan.moves.length
      if (!mode.rush && turn === 2) { // the small white circles
        const next = calculatePlan({ ...state, board: plan.board, hand: null, inventory: [], used: [], architectDefeated: false })
        follow(afterRun(plan.board, { ...atlasRules({ ...state, inventory: [] }), used: [], architectDefeated: false }).board, next.steps.map(({ i, card }) => [i, card]), cap)
        later += next.steps.length
      }
      board = plan.board.map((c, i) => (c && i !== 76 && i !== boss && !rnd(14) ? null : c))
    }
  }
  assert.ok(steps > 80 && later > 80, `${steps} steps and ${later} later ones are too few to say anything`)
})
