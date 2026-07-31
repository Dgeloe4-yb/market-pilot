import assert from 'node:assert/strict'
import { existsSync, readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import {
  actionsFor,
  libraryCardModel,
  panelMemberModel,
  toggleRequiredPersona,
} from './personaLibraryState.js'

const realPersona = {
  persona_id: 'persona_real_001',
  persona_type: 'real',
  availability_status: 'active',
  source_account_id: 'acct-secret',
  nickname: 'secret-nickname',
  ip_region: 'Guangdong',
  profile_url: 'https://example.com/private',
  profile: {
    experience_signals: ['经常比较同类产品'],
    expression_style: ['直接', '重视细节'],
    interest_signals: ['护肤', '成分'],
    evidence_refs: ['evidence-public-1'],
    stable_fields: {
      source_platform: 'rednote',
      follower_count: 120,
    },
  },
  membership: {
    tags: ['高意向'],
    note: '下轮继续观察',
    group: '核心用户',
  },
}

const customPersona = {
  persona_id: 'persona_custom_001',
  persona_type: 'custom',
  owned: true,
  availability_status: 'active',
  latest_version_id: 'version_internal_001',
  profile: {
    name: '预算谨慎的独立设计师',
    description: '需要清楚说明投入与回报。',
    facts: ['经营个人工作室'],
    traits: ['务实'],
  },
}

assert.deepEqual(actionsFor(realPersona), [
  'unfavorite',
  'edit_membership',
  'require',
])
assert.equal(actionsFor(realPersona).includes('edit_core'), false)
assert.deepEqual(actionsFor({ ...realPersona, membership: null }), ['favorite'])
assert.deepEqual(
  actionsFor({ ...realPersona, availability_status: 'withdrawn' }),
  ['unfavorite', 'edit_membership'],
)
assert.deepEqual(
  actionsFor({ ...realPersona, membership: null, availability_status: 'withdrawn' }),
  [],
)
assert.equal(actionsFor(customPersona).includes('edit'), true)
assert.equal(actionsFor(customPersona).includes('delete'), true)
assert.equal(actionsFor({ ...customPersona, owned: false }).includes('edit'), false)
assert.equal(actionsFor({ ...customPersona, owned: false }).includes('delete'), false)
assert.equal(actionsFor({ ...customPersona, availability_status: 'source_unavailable' }).includes('require'), false)

const realZh = libraryCardModel(realPersona, 'zh-CN')
assert.equal(realZh.typeLabel, '真实人设')
assert.equal(realZh.availabilityLabel, '可用')
assert.deepEqual(realZh.signals, ['经常比较同类产品', '直接', '重视细节', '护肤', '成分'])
assert.deepEqual(realZh.membership, realPersona.membership)
assert.equal('source_account_id' in realZh, false)
assert.equal('nickname' in realZh, false)
assert.equal('ip_region' in realZh, false)
assert.equal('profile_url' in realZh, false)
assert.equal(JSON.stringify(realZh).includes('acct-secret'), false)
assert.equal(JSON.stringify(realZh).includes('secret-nickname'), false)
assert.equal(JSON.stringify(realZh).includes('https://'), false)

const customEn = libraryCardModel(customPersona, 'en')
assert.equal(customEn.typeLabel, 'Custom persona')
assert.equal(customEn.availabilityLabel, 'Available')
assert.equal(customEn.title, '预算谨慎的独立设计师')
assert.equal(customEn.summary, '需要清楚说明投入与回报。')
assert.equal('latest_version_id' in customEn, false)

const requiredEvents = []
const firstRequired = toggleRequiredPersona([], realPersona, (ids) => requiredEvents.push(ids))
assert.deepEqual(firstRequired, ['persona_real_001'])
assert.deepEqual(requiredEvents, [['persona_real_001']])
const removedRequired = toggleRequiredPersona(firstRequired, realPersona, (ids) => requiredEvents.push(ids))
assert.deepEqual(removedRequired, [])
assert.deepEqual(requiredEvents.at(-1), [])
assert.deepEqual(
  toggleRequiredPersona(['persona_other', 'persona_other'], realPersona),
  ['persona_other', 'persona_real_001'],
)
assert.throws(
  () => toggleRequiredPersona([], { ...realPersona, availability_status: 'withdrawn' }),
  /persona_not_available/,
)

const panelZh = panelMemberModel({
  panel_member_id: 'P007',
  display_name: 'anonymous-respondent-P007',
  persona_id: 'persona-real-must-not-render',
  persona_version_id: 'version-must-not-render',
  persona_type: 'real',
  availability_status: 'active',
  membership: null,
  profile: realPersona.profile,
  source_account_id: 'account-must-not-render',
  masked_nick: 'nick-must-not-render',
}, 'zh-CN')
assert.equal(panelZh.panelMemberLabel, '本次面板编号 P007')
assert.equal(panelZh.typeLabel, '真实人设')
assert.equal(panelZh.canFavorite, true)
assert.equal(panelZh.title, 'anonymous-respondent-P007')
assert.equal(JSON.stringify(panelZh).includes('persona-real-must-not-render'), false)
assert.equal(JSON.stringify(panelZh).includes('version-must-not-render'), false)
assert.equal(JSON.stringify(panelZh).includes('nick-must-not-render'), false)

const panelEn = panelMemberModel({
  panel_member_id: 'P008',
  persona_type: 'custom',
  profile: customPersona.profile,
}, 'en')
assert.equal(panelEn.panelMemberLabel, 'Panel member P008')
assert.equal(panelEn.typeLabel, 'Custom persona')
assert.equal(panelEn.title, customPersona.profile.name)

const panelRealFallback = panelMemberModel({
  panel_member_id: 'P010',
  persona_type: 'real',
  profile: realPersona.profile,
}, 'en')
assert.equal(panelRealFallback.title, 'Respondent P010')

const dimensionSchema = [
  { key: 'decision_trigger', label: 'Decision trigger' },
  { key: 'budget', label: 'Budget' },
]
const dimensionPanel = panelMemberModel({
  panel_member_id: 'P009',
  persona_type: 'real',
  availability_status: 'active',
  profile: realPersona.profile,
  study_profile: {
    evidence_depth: 'thin',
    cohort_eligibility: 'unknown',
    dimension_values: [
      {
        dimension_key: 'decision_trigger',
        value: 'Needs proof',
        status: 'evidenced',
        confidence: 'medium',
        evidence_refs: ['evidence-public-1'],
      },
      {
        dimension_key: 'budget',
        value: null,
        status: 'NA',
        confidence: 'low',
        evidence_refs: [],
      },
    ],
  },
}, 'en', dimensionSchema)
assert.deepEqual(dimensionPanel.dimensionChips, ['Decision trigger: Needs proof'])
assert.equal(dimensionPanel.dimensions.length, 2)
assert.equal(dimensionPanel.dimensions[1].label, 'Budget')
assert.equal(dimensionPanel.dimensions[1].status, 'NA')
assert.equal(dimensionPanel.dimensions[1].displayValue, 'NA')

const researchDir = fileURLToPath(new URL('.', import.meta.url))
const personaLibraryPath = fileURLToPath(new URL('./PersonaLibrary.jsx', import.meta.url))
const personaClusterPath = fileURLToPath(new URL('../workbench/PersonaCluster.jsx', import.meta.url))
const researchPagePath = fileURLToPath(new URL('../pages/Research.jsx', import.meta.url))
const resultPath = fileURLToPath(new URL('../workbench/Result.jsx', import.meta.url))
const responsesPanelPath = fileURLToPath(new URL('./ResponsesPanel.jsx', import.meta.url))
const evidenceDrawerPath = fileURLToPath(new URL('./EvidenceDrawer.jsx', import.meta.url))
assert.ok(existsSync(personaLibraryPath), 'PersonaLibrary component must exist')
const librarySource = readFileSync(personaLibraryPath, 'utf8')
const clusterSource = readFileSync(personaClusterPath, 'utf8')
const researchSource = readFileSync(researchPagePath, 'utf8')
const resultSource = readFileSync(resultPath, 'utf8')
const responsesPanelSource = readFileSync(responsesPanelPath, 'utf8')
const evidenceDrawerSource = readFileSync(evidenceDrawerPath, 'utf8')
assert.match(librarySource, /useLocale/)
assert.match(librarySource, /onRequiredChange/)
assert.match(librarySource, /onDraftCustom/)
assert.match(librarySource, /onConfirmCustom/)
assert.match(librarySource, /onEditCustom/)
assert.match(librarySource, /onDeleteCustom/)
assert.match(librarySource, /toggleRequiredPersona\(requiredPersonaIds, persona, onRequiredChange\)/)
assert.match(librarySource, /确认删除|Confirm delete/)
assert.match(librarySource, /if \(result !== null\) setEditing\(null\)/)
assert.doesNotMatch(librarySource, /fetch\s*\(/)
assert.doesNotMatch(librarySource, /source_account_id|masked_nick|nickname|ip_region|profile_url/)
assert.match(clusterSource, /panelMemberModel/)
assert.match(clusterSource, /dimensionChips/)
assert.match(clusterSource, /member\.dimensions/)
assert.match(clusterSource, /onFavorite/)
assert.doesNotMatch(clusterSource, /masked_nick|source_account_id|nickname|ip_region|profile_url/)
assert.doesNotMatch(clusterSource, /card\.persona_id/)
assert.match(researchSource, /import PersonaCluster/)
assert.match(researchSource, /researchApi\.panel\(state\.runId\)/)
assert.match(researchSource, /researchApi\.favoritePanelMember/)
assert.match(researchSource, /<PersonaCluster/)
assert.match(resultSource, /data\.practitioner_note/)
assert.match(resultSource, /data\.aspects_uncovered/)
assert.match(resultSource, /report\.机会与风险/)
assert.doesNotMatch(responsesPanelSource, /\{error\}/)
assert.doesNotMatch(evidenceDrawerSource, /\{error\}/)
assert.ok(researchDir.endsWith('research\\') || researchDir.endsWith('research/'))

console.log('persona library state assertions passed')
