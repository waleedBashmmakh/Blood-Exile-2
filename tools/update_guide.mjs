// Rebuilds data/direction.json.gz: the map of the game's areas and how they join, the game's own objectives,
// and the Ritual chain with the Head of the King. Everything is read from the installed game; it does not
// have to run. Nothing here is part of the app itself.
//
//   cd tools
//   npm install --prefix . --ignore-scripts pathofexile-dat
//   node update_guide.mjs "D:/SteamLibrary/steamapps/common/Path of Exile 2"
import * as fs from 'node:fs'
import { gzipSync } from 'node:zlib'
import { open, plain } from './gamedata.mjs'

const OUT = new URL('../data/direction.json.gz', import.meta.url)
const { game, table } = await open(process.argv[2] ?? 'C:/Program Files (x86)/Steam/steamapps/common/Path of Exile 2')

// which version of the game this is: its log says so when the game starts (the same reading as update_sheet.mjs)
function version() {
  for (const name of ['LatestClient.txt', 'Client.txt']) {
    try {
      const f = fs.openSync(`${game}/logs/${name}`), size = fs.fstatSync(f).size
      for (let end = size; end > 0; end -= 4e6) {
        const buf = Buffer.alloc(Math.min(4e6 + 200, end))
        fs.readSync(f, buf, 0, buf.length, Math.max(0, end - buf.length))
        const found = [...buf.toString('latin1').matchAll(/poe2_production\/tags\/([\w.]+)/g)].at(-1)?.[1]
        if (found) { fs.closeSync(f); return found }
      }
      fs.closeSync(f)
    } catch {}
  }
  throw new Error('the version was not found in the log: start the game once and try again')
}

const wa = await table('WorldAreas'), mv = await table('MonsterVarieties')
const quests = await table('Quest'), states = await table('QuestStates'), flags = await table('QuestFlags')
const base = await table('BaseItemTypes'), cur = await table('CurrencyItems'), cs = await table('ClientStrings')
const questItems = await table('QuestItems')

const usable = (s) => !!s && !/\bDNT\b|UNUSED|FILL ME IN|\[DNT|NOT USED|placeholder/i.test(s)
const flagName = (i) => flags[i]?.Id ?? String(i)
const itemName = (i) => usable(base[i]?.Name) ? base[i].Name : ''
const areaIds = wa.map(r => r.Id ?? '')
const known = new Set(areaIds.filter(id => id && id !== 'NULL'))
const areaOf = (rows) => (rows ?? []).map(k => areaIds[k]).filter(id => known.has(id))

// ---- the areas, with the ways between them
const areas = {}
wa.forEach((r) => {
  if (!known.has(r.Id)) return
  areas[r.Id] = {
    n: plain(r.Name ?? ''), act: r.Act ?? 0, level: r.AreaLevel ?? 0,
    town: !!r.IsTown, hideout: !!r.IsHideout, map: !!r.IsMapArea, unique: !!r.IsUniqueMapArea, waypoint: !!r.HasWaypoint,
    to: areaOf(r.Connections),
    boss: [...new Set((r.Bosses_MonsterVarietiesKeys ?? []).map(k => mv[k]?.Name).filter(usable))],
    about: plain(r.Description ?? ''),
  }
})

// ---- what the game tells the player to do, in its own words
const out = {}
states.forEach((s) => {
  const q = quests[s.Quest]
  const text = plain(s.Text ?? '')
  if (!q || !usable(q.Name) || !text) return
  const o = out[q.Id] ??= {name: plain(q.Name), act: q.Act ?? 0, states: []}
  o.states.push({
    order: s.Order ?? 0, text, msg: plain(s.Message ?? ''), pin: plain(s.MapPinsText ?? ''),
    areas: areaOf(s.WorldArea),
    need: (s.FlagsPresent ?? []).map(flagName), not: (s.FlagsMissing ?? []).map(flagName),
    item: [].concat(s.QuestItem ?? []).map(itemName).filter(Boolean),
  })
})
for (const q of Object.values(out)) q.states.sort((a, b) => b.order - a.order)      // the last state is the first step

// ---- the Ritual chain: its items, its words and its two places
const textOf = (i) => {
  const c = cur.find(r => r.BaseItemType === i)
  const qi = questItems.find(r => r.BaseItemType === i)
  const said = c ? plain(c.Directions || c.Description || '') : ''
  return said || plain(cs[qi?.Description]?.Text ?? '') || plain(cs[qi?.HelpText]?.Text ?? '')
}
const find = (re) => base.map((r, i) => [i, r]).filter(([, r]) => re.test(r.Id ?? ''))
const items = {}
for (const [i, r] of find(/Currency\/Ritual\/RitualPinnacleKey$|MapFragments\/CurrencyRitualBossFragment$|Pinnacle\/RitualPinnacleEffigyPiece$|MapFragments\/RiteOfTheNamelessFragment$|QuestItems\/RitualPinnacleEffigyPieceQuest\d+$/)) {
  items[r.Id] = {name: r.Name ?? '', says: textOf(i)}
}
const WORDS = ['EndGamePinnacleBossRitualDoorTitle', 'EndGamePinnacleBossRitualDoorDescription', 'EndGamePinnacleBossRitualErrorMissingKey',
  'RitualWendigoBossFightStartButton', 'TributeButtonPopup', 'EndgameForestRevealNeedAudience', 'EndgameForestRevealNeedToRevealQuestFirst',
  'RitualCollectedPointsTitle', 'ItemDescriptionRitualPinnacleEffigyPieceQuest', 'TitleCardKingInTheMistsArenaSubtitle',
  'AtlasPassiveEndgameRitualMemoryLineMapsChosen']
const said = new Map(cs.filter(r => r.Id).map(r => [r.Id, plain(r.Text ?? '')]))
const words = Object.fromEntries(WORDS.map(w => [w, said.get(w) ?? '']).filter(([, t]) => t))
// the two places, as the quest's own states name them
const where = (msg) => states.filter(s => plain(s.Message ?? '') === msg).flatMap(s => areaOf(s.WorldArea))[0] ?? ''
const ritual = {quest: 'EndgameLeagueRitual', items, words, crux: where('Pick up the Head of the King'), caer: where('Defeat the Bodach')}

// ---- the Atlas: what each node carries, which tower reveals it, what gates the reveal.
// The tables say nothing about where a node lies on the screen: AtlasNode and AtlasRegions are empty in this game.
const objT = await table('EndgameMapObjectives'), bioT = await table('EndgameMapBiomes')
const nodeT = await table('EndgameMapAtlas'), mapT = await table('EndgameMaps'), towT = await table('EndgameMapAtlasTowers')
const revT = await table('EndgameMapRevealTypes'), conT = await table('EndgameMapContent').catch(() => [])
const objectives = Object.fromEntries(objT.map(r => [r.Id, {text: plain(r.ObjectiveText ?? ''), done: plain(r.CompletionText ?? '')}]))
const biomes = Object.fromEntries(bioT.map(r => [r.Id, {name: plain(r.Name ?? ''), area: areaIds[r.WorldArea] ?? '', boss: areaIds[r.BossWorldArea] ?? ''}]))
const nodes = {}
nodeT.forEach((r, i) => {
  const maps = (r.Map ?? []).map(k => mapT[k]?.WorldArea).filter(k => k != null).map(k => areaIds[k]).filter(id => known.has(id))
  const objective = r.MapObjective != null ? objT[r.MapObjective]?.Id ?? '' : ''
  const here = (r.Biome ?? []).map(k => bioT[k]?.Name).filter(Boolean)
  if (!maps.length && !objective && !here.length) return
  nodes[i] = {maps, objective, biomes: here}
})
const towers = towT.map(r => ({reveal: revT[r.RevealType]?.Id ?? '', nodes: r.AtlasNodes ?? [], tower: r.TowerAtlas ?? [], fortress: r.FortressAtlas ?? []}))
// the scripts of a reveal name the areas it happens in
const reveals = revT.map(r => {
  const both = `${r.Script1 ?? ''} ${r.Script2 ?? ''}`
  return {id: r.Id, areas: [...known].filter(id => new RegExp(`\\b${id}\\b`).test(both))}
})
const maps = {}
mapT.forEach((m) => {
  const id = areaIds[m.WorldArea]
  if (!known.has(id)) return
  maps[id] = {flavour: plain(m.FlavourText ?? ''), content: (m.MapContent ?? []).map(k => plain(conT[k]?.Name ?? '')).filter(Boolean)}
})
// every map of the Atlas: which biomes it can lie in and which lie next to it
const locT = await table('EndgameMapLocations')
const locations = {}
locT.forEach((r) => {
  const id = areaIds[mapT[r.Map]?.WorldArea]
  if (!known.has(id)) return
  locations[id] = {
    biomes: (r.Biomes ?? []).map(k => bioT[k]?.Name).filter(Boolean),
    next: (r.AdjacentBiomes ?? []).map(k => bioT[k]?.Name).filter(Boolean),
  }
})
const content = Object.fromEntries(conT.map(r => [r.Id, {name: plain(r.Name ?? ''), text: plain(r.Description ?? '')}]))
const atlas = {objectives, biomes, nodes, towers, reveals, maps, locations, content}

const data = {patch: version(), made: new Date().toISOString().slice(0, 10), areas, quests: out, ritual, atlas}
const bytes = gzipSync(Buffer.from(JSON.stringify(data)))
fs.writeFileSync(OUT, bytes)
console.log(`direction.json.gz: ${Object.keys(areas).length} areas, ${Object.keys(out).length} quests, ` +
  `${Object.values(out).reduce((n, q) => n + q.states.length, 0)} objectives, ${Object.keys(items).length} ritual items, ${bytes.length} bytes`)
for (const [id, i] of Object.entries(items)) console.log(' ', id.split('/').pop(), '|', i.name || '(no name)', '|', i.says)
console.log('ritual:', JSON.stringify({quest: ritual.quest, crux: ritual.crux, caer: ritual.caer}))
console.log(`atlas: ${Object.keys(nodes).length} nodes that carry something, ${towers.length} towers, ${Object.keys(objectives).length} objectives, ${Object.keys(biomes).length} biomes, ${Object.keys(maps).length} maps`)
