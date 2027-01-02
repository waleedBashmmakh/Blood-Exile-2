import { rooms, restricted } from './rooms.mjs'

export const coord = (i) => 'ABCDEFGHI'[i % 9] + (1 + Math.floor(i / 9))
export const adj = Array.from({ length: 81 }, (_, i) =>
  [i - 9, i % 9 === 8 ? -1 : i + 1, i + 9, i % 9 === 0 ? -1 : i - 1].filter((x) => x >= 0 && x < 81),
)
export const direction = (i, j) => ({ '-9': 1, 1: 2, 9: 4, '-1': 8 })[j - i]
export const pairedRoom = { thaumaturge: 'corruption', corruption: 'thaumaturge' }
const anyNeighbor = new Set(['path', 'architect', ...restricted])
export const canExtendFrom = (room) => room.id === 'path' || rooms[room.id].links.length > 0
export const pathAnchor = (c) => c.id === 'path' && !c.converted
export const needsAnchor = (id) => id === 'path' || id === 'generator'
export const rebuild = (path) => ({ ...path, converted: true })
export const clearRebuilt = (path) => ({ ...path, converted: false })
export function connects(a, b, i, j) {
  if (!a || !b) return false
  if (a.id === 'generator' && b.id === 'path') return !!(b.mask & direction(j, i))
  if (b.id === 'generator' && a.id === 'path') return !!(a.mask & direction(i, j))
  if (a.id === 'garrison' && b.id === 'synth') return a.t === 1
  if (b.id === 'garrison' && a.id === 'synth') return b.t === 1
  return (
    anyNeighbor.has(a.id) ||
    anyNeighbor.has(b.id) ||
    rooms[a.id].links.includes(b.id) ||
    rooms[b.id].links.includes(a.id)
  )
}
export const carries = (b, i, card, j) =>
  pathAnchor(b[j]) && (card.id === 'path' ? !!(card.mask & direction(i, j)) : connects(card, b[j], i, j))
export const linked = (b, i) => adj[i].filter((j) => connects(b[i], b[j], i, j))
export function reachable(b, from = 76) {
  const seen = new Set(b[from] ? [from] : [])
  for (const i of seen) for (const j of linked(b, i)) seen.add(j)
  return seen
}
// a Path whose exits shrank to the ones in use was hit by a run and rebuilt by the game
export function matchExits(b, card, i, mask) {
  const before = b[i]
  if (card.mask === mask) return card
  if (before?.id === 'path' && before.mask === mask) return before
  const { seen, ...path } = card
  const leads = (j) => !(mask & direction(i, j)) || connects(before, b[j], i, j)
  if (before?.seen && before.mask & ~mask && adj[i].every(leads)) return rebuild({ ...path, mask })
  return { ...path, mask }
}
export function needsConnection(c) {
  return !!c && c.id !== 'architect' && !restricted.includes(c.id)
}
