import { useEffect, useState } from 'react'
import { ArrowLeft, ArrowRight, Check, Globe, LoaderCircle, Lock, Sparkles } from 'lucide-react'
import { api } from './api/client'
import type { DesignVersionResponse, InterviewAnswer, InterviewQuestion, PlanRequest, ProjectResponse } from './types/api'

type Props = {
  initialProjectId?: string | null
  onBack: () => void
  onQuestionsRoute?: (project: ProjectResponse) => void
  onGenerated: (result: DesignVersionResponse, project?: ProjectResponse) => void
}

export function DiscoveryFlow({ initialProjectId, onBack, onQuestionsRoute, onGenerated }: Props) {
  const [idea, setIdea] = useState('')
  const [projectName, setProjectName] = useState('')
  const [appName, setAppName] = useState('')
  const [isPublic, setIsPublic] = useState(false)
  const [project, setProject] = useState<ProjectResponse | null>(null)
  const [questions, setQuestions] = useState<InterviewQuestion[]>([])
  const [knownFacts, setKnownFacts] = useState<string[]>([])
  const [analysisMode, setAnalysisMode] = useState<string>('deterministic')
  const [currentIndex, setCurrentIndex] = useState(0)
  const [answers, setAnswers] = useState<InterviewAnswer[]>([])
  const [choice, setChoice] = useState<string[]>([])
  const [customSelected, setCustomSelected] = useState(false)
  const [customText, setCustomText] = useState('')
  const [started, setStarted] = useState(false)
  const [done, setDone] = useState(false)
  const [busy, setBusy] = useState(false)
  const [loadingProject, setLoadingProject] = useState(false)
  const [error, setError] = useState('')

  // Hydrate discovery state when navigating directly to /{project}/{app}-{id}-questions
  useEffect(() => {
    if (!initialProjectId) return
    if (project?.id === initialProjectId) return
    let live = true
    setLoadingProject(true)
    setError('')
    api.getProject(initialProjectId).then(p => {
      if (!live) return
      setProject(p)
      setProjectName(p.name)
      setAppName(p.app_name ?? '')
      setIdea(p.description ?? '')
      setIsPublic(Boolean(p.is_public))
      const savedQs = p.discovery_questions ?? []
      const savedAs = p.discovery_answers ?? []
      if (savedQs.length > 0) {
        setQuestions(savedQs)
        setAnswers(savedAs)
        setStarted(true)
        const answeredSet = new Set(savedAs.map(a => a.question_id))
        const firstUnanswered = savedQs.findIndex(q => !answeredSet.has(q.id))
        if (firstUnanswered === -1) {
          setDone(true)
          setCurrentIndex(savedQs.length)
        } else {
          setDone(false)
          setCurrentIndex(firstUnanswered)
        }
      }
    }).catch(() => {
      if (live) setError('Could not load discovery questions for this project.')
    }).finally(() => {
      if (live) setLoadingProject(false)
    })
    return () => { live = false }
  }, [initialProjectId])

  const question = !done ? (questions[currentIndex] ?? null) : null
  const isReadOnly = Boolean(project && project.access_role && project.access_role !== 'owner' && project.access_role !== 'editor')

  const syncSelectionFor = (q: InterviewQuestion | null, list: InterviewAnswer[]) => {
    if (!q) {
      setChoice([])
      setCustomSelected(false)
      setCustomText('')
      return
    }
    const existing = list.find(a => a.question_id === q.id)
    if (!existing) {
      setChoice([])
      setCustomSelected(false)
      setCustomText('')
      return
    }
    const vals = Array.isArray(existing.answer) ? existing.answer.map(String) : existing.answer ? [String(existing.answer)] : []
    const opts = new Set(q.options)
    const known = vals.filter(v => opts.has(v))
    const extra = vals.filter(v => !opts.has(v))
    setChoice(known)
    setCustomSelected(extra.length > 0)
    setCustomText(extra.join(', '))
  }

  const toggleVisibility = async () => {
    const next = !isPublic
    setIsPublic(next)
    if (project && !isReadOnly) {
      try {
        const updated = await api.updateProject(project.id, { is_public: next })
        setProject(updated)
      } catch {
        setIsPublic(!next)
        setError('Could not update project visibility.')
      }
    }
  }

  const start = async () => {
    if (idea.trim().length < 5) { setError('Describe the app in a little more detail.'); return }
    setBusy(true); setError('')
    try {
      const response = await api.discover({ app_description: idea.trim(), answers: [] })
      const resolvedName = projectName.trim() || idea.trim().split(/[.!?]/)[0].slice(0, 60) || 'New architecture'
      const resolvedAppName = appName.trim() || resolvedName
      setProjectName(resolvedName)
      setAppName(resolvedAppName)
      setQuestions(response.questions)
      setKnownFacts(response.analyzed_known_facts ?? [])
      setAnalysisMode(response.analysis_mode ?? 'deterministic')
      setAnswers([])
      setCurrentIndex(0)
      setChoice([])
      setCustomSelected(false)
      setCustomText('')
      setDone(response.questions.length === 0)
      setStarted(true)

      const saved = project && !isReadOnly
        ? await api.updateProject(project.id, {
            name: resolvedName,
            app_name: resolvedAppName,
            description: idea.trim(),
            is_public: isPublic,
            discovery_questions: response.questions,
            discovery_answers: [],
          })
        : await api.createProject({
            name: resolvedName,
            app_name: resolvedAppName,
            description: idea.trim(),
            is_public: isPublic,
            discovery_questions: response.questions,
            discovery_answers: [],
          })
      setProject(saved)
      onQuestionsRoute?.(saved)
    } catch (e) { setError(e instanceof Error ? e.message.replace(/^API \d+:\s*/, '') : 'Could not start discovery.') }
    finally { setBusy(false) }
  }

  const resolvedChoice = (base = choice, useCustom = customSelected, typed = customText): string[] => {
    const trimmed = typed.trim()
    if (!question?.multiple) return useCustom ? (trimmed ? [trimmed] : []) : base
    return useCustom && trimmed ? [...base, trimmed] : base
  }

  const answer = (value?: string[]) => {
    const finalValue = value ?? resolvedChoice()
    if (!question) return
    if (!finalValue.length) {
      if (customSelected) setError('Type your custom answer before continuing.')
      return
    }
    setError('')
    const entry: InterviewAnswer = { question_id: question.id, answer: question.multiple ? finalValue : finalValue[0] }
    const nextAnswers = [...answers.filter(a => a.question_id !== question.id), entry]
    setAnswers(nextAnswers)

    if (project && !isReadOnly) {
      void api.updateProject(project.id, { discovery_answers: nextAnswers }).catch(() => undefined)
    }

    const nextIdx = currentIndex + 1
    if (nextIdx >= questions.length) {
      setDone(true)
      setCurrentIndex(questions.length)
      syncSelectionFor(null, nextAnswers)
    } else {
      setCurrentIndex(nextIdx)
      syncSelectionFor(questions[nextIdx], nextAnswers)
    }
  }

  const goBackQuestion = () => {
    setError('')
    if (done && questions.length > 0) {
      const idx = questions.length - 1
      setDone(false)
      setCurrentIndex(idx)
      syncSelectionFor(questions[idx], answers)
      return
    }
    if (currentIndex > 0) {
      const idx = currentIndex - 1
      setCurrentIndex(idx)
      syncSelectionFor(questions[idx], answers)
      return
    }
    setStarted(false)
    setDone(false)
  }

  const generate = async () => {
    if (isReadOnly) return
    setBusy(true); setError('')
    try {
      const capabilities = answers.find(a => a.question_id === 'core_capabilities')?.answer
      const selected = Array.isArray(capabilities) ? capabilities : capabilities ? [capabilities] : []
      const functional = selected.map((title: string, i: number) => ({
        id: `cap-${i + 1}`,
        title,
        description: `The first release supports ${title.toLowerCase()}.`,
        priority: 'must' as const,
      }))
      const context = [
        'USER REVIEWED ARCHITECTURE DISCOVERY (SENIOR SYSTEM DESIGNER REVIEW):',
        ...answers.map(a => `${a.question_id}: ${Array.isArray(a.answer) ? a.answer.join('; ') : a.answer}`),
        'Use these choices as constraints. Keep assumptions explicit, compare viable approaches, and cite only retrieved knowledge sources.',
      ].join('\n')
      const resolvedName = projectName.trim() || 'New architecture'
      const resolvedAppName = appName.trim() || resolvedName
      const activeProject = project
        ? await api.updateProject(project.id, {
            name: resolvedName,
            app_name: resolvedAppName,
            description: idea.trim(),
            is_public: isPublic,
            discovery_questions: questions,
            discovery_answers: answers,
          })
        : await api.createProject({
            name: resolvedName,
            app_name: resolvedAppName,
            description: idea.trim(),
            is_public: isPublic,
            discovery_questions: questions,
            discovery_answers: answers,
          })
      setProject(activeProject)
      const discoveryMeta = await api.discover({ app_description: idea.trim(), answers })
      const plan: PlanRequest = {
        app_description: idea.trim(),
        requirements: discoveryMeta.inferred_requirements,
        functional_requirements: functional,
        interview_answers: answers,
        discovery_context: context,
      }
      const generated = await api.generatePlan(activeProject.id, plan)
      onGenerated(generated, activeProject)
    } catch (e) { setError(e instanceof Error ? e.message.replace(/^API \d+:\s*/, '') : 'Architecture generation failed.') }
    finally { setBusy(false) }
  }

  const totalQ = questions.length
  const progress = started ? (done ? 100 : totalQ ? Math.round(((currentIndex) / totalQ) * 100) : 0) : 0
  const toggle = (option: string) => {
    setError('')
    if (question?.multiple) {
      setChoice(current => current.includes(option) ? current.filter(x => x !== option) : [...current, option])
    } else {
      setCustomSelected(false)
      setChoice([option])
    }
  }
  const toggleCustom = () => {
    setError('')
    if (question?.multiple) {
      setCustomSelected(cur => !cur)
    } else {
      setChoice([])
      setCustomSelected(true)
    }
  }
  const canContinue = question ? (question.multiple ? (choice.length > 0 || (customSelected && customText.trim().length > 0)) : (customSelected ? customText.trim().length > 0 : choice.length > 0)) : false
  const customLetter = question ? String.fromCharCode(65 + question.options.length) : 'E'

  return <main className="discovery-page">
    <header className="discovery-top">
      <button className="text-action" onClick={onBack}><ArrowLeft size={16}/> Back</button>
      <span>SYSTEM DESIGN STUDIO <i/> SENIOR ARCHITECT DISCOVERY</span>
      <span>{isPublic ? 'PUBLIC · LIBRARY' : 'PRIVATE PROJECT'}</span>
    </header>
    <section className="discovery-card">
      <div className="discovery-progress"><span style={{width:`${progress}%`}}/></div>
      <div className="discovery-inner">
        {loadingProject ? (
          <div style={{ display: 'flex', alignItems: 'center', gap: 10, padding: '24px 0' }}>
            <LoaderCircle className="spin" size={18}/> Loading discovery session…
          </div>
        ) : !started ? (
          <>
            <div className="discovery-step">01 <span>PROJECT BRIEF</span></div>
            <div className="discovery-icon"><Sparkles size={20}/></div>
            <h1>What are you building?</h1>
            <p className="discovery-lead">Describe your entire app. I’ll act as a Senior System Designer, skip what you already answered, and ask 5–15 focused follow-up questions to fill every architectural gap.</p>
            <label className="discovery-label">PROJECT NAME<input value={projectName} onChange={e=>setProjectName(e.target.value)} placeholder="e.g. SeatFlow"/></label>
            <label className="discovery-label">APP NAME (USED IN URL)<input value={appName} onChange={e=>setAppName(e.target.value)} placeholder="e.g. ticketing-platform"/></label>
            <label className="discovery-label">DESCRIBE YOUR APP<textarea value={idea} onChange={e=>setIdea(e.target.value)} placeholder="Who uses it, core workflows, expected scale, databases or constraints you already know, and key problems to solve…" rows={6}/></label>
            <button
              type="button"
              className={`visibility-toggle${isPublic ? ' is-public' : ''}`}
              aria-pressed={isPublic}
              onClick={() => void toggleVisibility()}
            >
              <span className="visibility-icon">{isPublic ? <Globe size={16}/> : <Lock size={16}/>}</span>
              <span className="visibility-copy">
                <b>{isPublic ? 'Public project' : 'Private project'}</b>
                <small>{isPublic ? 'Visible in the Community Library. Only you can edit it; others can view only.' : 'Only visible in your My Projects (and collaborators you invite).'}</small>
              </span>
              <span className="visibility-pill">{isPublic ? 'PUBLIC' : 'PRIVATE'}</span>
            </button>
            <div className="discovery-hint">Tip: Include any known stack, scale, or SLA details — I won’t re-ask questions already answered here.</div>
            <button className="button button-primary discovery-next" disabled={busy} onClick={()=>void start()}>
              {busy ? <><LoaderCircle className="spin" size={16}/> Analyzing brief…</> : <>Analyze &amp; ask questions <ArrowRight size={16}/></>}
            </button>
          </>
        ) : done || !question ? (
          <>
            <div className="discovery-step">REVIEW <span>YOUR DESIGN INPUTS</span></div>
            <div className="discovery-icon"><Check size={20}/></div>
            <h1>Ready to sketch your system</h1>
            <p className="discovery-lead">I collected {answers.length} decisions across {totalQ} gap-analysis questions. The proposal will reflect these choices and call out any remaining assumptions.</p>
            <label className="discovery-label">PROJECT NAME<input value={projectName} disabled={isReadOnly} onChange={e=>setProjectName(e.target.value)}/></label>
            {!isReadOnly && (
              <button
                type="button"
                className={`visibility-toggle${isPublic ? ' is-public' : ''}`}
                aria-pressed={isPublic}
                onClick={() => void toggleVisibility()}
                style={{ marginBottom: 14 }}
              >
                <span className="visibility-icon">{isPublic ? <Globe size={16}/> : <Lock size={16}/>}</span>
                <span className="visibility-copy">
                  <b>{isPublic ? 'Public project' : 'Private project'}</b>
                  <small>{isPublic ? 'Shown in Community Library (view-only for others).' : 'Private to your account.'}</small>
                </span>
                <span className="visibility-pill">{isPublic ? 'PUBLIC' : 'PRIVATE'}</span>
              </button>
            )}
            <div className="answer-review">
              {answers.map(a => (
                <div key={a.question_id}>
                  <b>{a.question_id.replace(/_/g,' ')}</b>
                  <span>{Array.isArray(a.answer) ? a.answer.join(', ') : String(a.answer)}</span>
                </div>
              ))}
            </div>
            <div className="discovery-actions">
              <button className="text-action" type="button" onClick={goBackQuestion}><ArrowLeft size={15}/> Back to questions</button>
              <button className="button button-primary" disabled={busy || isReadOnly} onClick={()=>void generate()}>
                {busy ? <><LoaderCircle className="spin" size={16}/> Building your architecture…</> : <>Generate architecture <Sparkles size={16}/></>}
              </button>
            </div>
          </>
        ) : (
          <>
            <div className="discovery-step">
              QUESTION {currentIndex + 1} OF {totalQ} <span>{question.category.toUpperCase()}</span>
              {analysisMode === 'llm' && <span> · SENIOR ARCHITECT AI</span>}
            </div>
            {knownFacts.length > 0 && currentIndex === 0 && (
              <div className="known-facts-box">
                <b>Already captured from your description (skipped):</b>
                <ul>{knownFacts.slice(0, 5).map(f => <li key={f}>{f}</li>)}</ul>
              </div>
            )}
            <h1>{question.question}</h1>
            <p className="discovery-lead">{question.explanation}</p>
            <div className="discovery-options">
              {question.options.map((option, i) => (
                <button
                  key={option}
                  type="button"
                  disabled={isReadOnly}
                  className={(!customSelected && choice.includes(option)) || (question.multiple && choice.includes(option)) ? 'discovery-option selected' : 'discovery-option'}
                  onClick={() => toggle(option)}
                >
                  <span className={question.multiple ? 'option-check' : 'option-radio'}>{choice.includes(option) ? '✓' : String.fromCharCode(65 + i)}</span>
                  <span>{option}</span>
                  {choice.includes(option) && <Check size={16}/>}
                </button>
              ))}
              {!isReadOnly && (
                <button type="button" className={customSelected ? 'discovery-option selected' : 'discovery-option'} onClick={toggleCustom}>
                  <span className={question.multiple ? 'option-check' : 'option-radio'}>{customSelected ? '✓' : customLetter}</span>
                  <span>Custom answer (type your own)</span>
                  {customSelected && <Check size={16}/>}
                </button>
              )}
              {customSelected && !isReadOnly && (
                <label className="discovery-label" style={{marginTop:4}}>
                  YOUR CUSTOM ANSWER
                  <textarea autoFocus rows={2} value={customText} onChange={e=>{setCustomText(e.target.value);if(error)setError('')}} placeholder="Type your specific requirement or constraint…"/>
                </label>
              )}
            </div>
            {!isReadOnly && (
              <button className="recommend-link" type="button" disabled={busy} onClick={()=>answer(['Recommend the right starting point'])}>
                Not sure? Recommend an approach
              </button>
            )}
            <div className="discovery-actions">
              <button className="text-action" type="button" onClick={goBackQuestion}><ArrowLeft size={15}/> Back</button>
              {isReadOnly ? (
                <button className="button button-primary" type="button" onClick={() => { if (currentIndex + 1 < questions.length) setCurrentIndex(i => i + 1); else setDone(true) }}>
                  Next <ArrowRight size={15}/>
                </button>
              ) : (
                <button className="button button-primary" type="button" disabled={busy || !canContinue} onClick={()=>answer()}>
                  {currentIndex + 1 >= totalQ ? <>Review answers <ArrowRight size={15}/></> : <>Next <ArrowRight size={15}/></>}
                </button>
              )}
            </div>
          </>
        )}
        {error && <div className="discovery-error">{error}</div>}
      </div>
    </section>
    <p className="discovery-foot">Your brief guides the Senior Architect review. Only missing or ambiguous areas are asked (5–15 questions, no repeats).</p>
  </main>
}
