const VIEW_BY_PHASE = Object.freeze({
  idle: 'loading',
  preflight: 'loading',
  source_confirmation: 'source_confirmation',
  source_declined: 'source_declined',
  plan_ready: 'plan',
  error: 'error',
})

export function resolvePreflightView(state) {
  return VIEW_BY_PHASE[state?.phase] || 'error'
}

export function publicPlan(plan = {}) {
  return {
    question: typeof plan.research_question === 'string' ? plan.research_question : '',
    audiencePolicy: plan.target_boundary?.constraint_policy || 'explicit_query_only',
    source: 'REDnote',
    requiredPersonas: Array.isArray(plan.required_persona_ids) ? [...plan.required_persona_ids] : [],
    outputLocale: plan.output_locale === 'zh-CN' ? 'zh-CN' : 'en',
    sourceAdjusted: plan.source_boundary?.confirmation === 'accepted_rednote',
  }
}
