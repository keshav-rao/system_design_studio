import { useState } from 'react'
import { ArrowLeft, ArrowRight, Check, LoaderCircle, Sparkles } from 'lucide-react'
import { api } from './api/client'
import type { DesignVersionResponse, InterviewAnswer, InterviewQuestion, PlanRequest } from './types/api'

type Props = { onBack: () => void; onGenerated: (result: DesignVersionResponse) => void }

export function DiscoveryFlow({ onBack, onGenerated }: Props) {
  const [idea, setIdea] = useState('')
  const [projectName, setProjectName] = useState('')
  const [answers, setAnswers] = useState<InterviewAnswer[]>([])
  const [question, setQuestion] = useState<InterviewQuestion | null>(null)
  const [questionTrail, setQuestionTrail] = useState<InterviewQuestion[]>([])
  const [choice, setChoice] = useState<string[]>([])
  const [customSelected, setCustomSelected] = useState(false)
  const [customText, setCustomText] = useState('')
  const [started, setStarted] = useState(false)
  const [done, setDone] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  const start = async () => {
    if (idea.trim().length < 5) { setError('Describe the app in a little more detail.'); return }
    setBusy(true); setError('')
    try {
      const response = await api.discover({ app_description: idea, answers: [] })
      setQuestion(response.questions[0] ?? null); setQuestionTrail(response.questions[0] ? [response.questions[0]] : []); setChoice([]); setCustomSelected(false); setCustomText(''); setDone(response.completed); setStarted(true)
      setProjectName(name => name.trim() || idea.split(/[.!?]/)[0].slice(0, 60))
    } catch (e) { setError(e instanceof Error ? e.message : 'Could not start discovery.') }
    finally { setBusy(false) }
  }

  const resolvedChoice = (base = choice, useCustom = customSelected, typed = customText): string[] => {
    const trimmed = typed.trim()
    if (!question?.multiple) return useCustom ? (trimmed ? [trimmed] : []) : base
    return useCustom && trimmed ? [...base, trimmed] : base
  }

  const answer = async (value?: string[]) => {
    const finalValue = value ?? resolvedChoice()
    if (!question) return
    if (!finalValue.length) {
      if (customSelected) setError('Type your custom answer before continuing.')
      return
    }
    const next = [...answers, { question_id: question.id, answer: question.multiple ? finalValue : finalValue[0] }]
    setAnswers(next); setChoice([]); setCustomSelected(false); setCustomText(''); setBusy(true); setError('')
    try {
      const response = await api.discover({ app_description: idea, answers: next })
      setQuestion(response.questions[0] ?? null); if (response.questions[0]) setQuestionTrail(history => [...history, response.questions[0]]); setDone(response.completed)
    } catch (e) { setError(e instanceof Error ? e.message : 'Could not load the next question.'); setAnswers(answers) }
    finally { setBusy(false) }
  }

  const generate = async () => {
    setBusy(true); setError('')
    try {
      const capabilities = answers.find(a => a.question_id === 'core_capabilities')?.answer
      const selected = Array.isArray(capabilities) ? capabilities : capabilities ? [capabilities] : []
      const functional = selected.map((title: string, i: number) => ({ id: `cap-${i + 1}`, title, description: `The first release supports ${title.toLowerCase()}.`, priority: 'must' as const }))
      const context = [
        'USER REVIEWED ARCHITECTURE DISCOVERY:',
        ...answers.map(a => `${a.question_id}: ${Array.isArray(a.answer) ? a.answer.join('; ') : a.answer}`),
        'Use these choices as constraints. Keep assumptions explicit, compare viable approaches, and cite only retrieved knowledge sources.',
      ].join('\n')
      const response = await api.discover({ app_description: idea, answers })
      const project = await api.createProject({ name: projectName || 'New architecture', description: idea })
      const plan: PlanRequest = { app_description: idea, requirements: response.inferred_requirements, functional_requirements: functional, interview_answers: answers, discovery_context: context }
      onGenerated(await api.generatePlan(project.id, plan))
    } catch (e) { setError(e instanceof Error ? e.message : 'Architecture generation failed.') }
    finally { setBusy(false) }
  }

  const progress = started ? (done ? 100 : Math.min(92, Math.round((answers.length / (answers.length + 2)) * 100))) : 0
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

  return <main className="discovery-page"><header className="discovery-top"><button className="text-action" onClick={onBack}><ArrowLeft size={16}/> Back</button><span> SYSTEM DESIGN STUDIO <i/> ARCHITECTURE DISCOVERY</span><span>PRIVATE SESSION</span></header>
    <section className="discovery-card"><div className="discovery-progress"><span style={{width:`${progress}%`}}/></div><div className="discovery-inner">
      {!started ? <><div className="discovery-step">01 <span>PROJECT BRIEF</span></div><div className="discovery-icon"><Sparkles size={20}/></div><h1>What are you building?</h1><p className="discovery-lead">Start with the product idea. I’ll ask only the questions that can change its architecture.</p><label className="discovery-label">PROJECT NAME<input value={projectName} onChange={e=>setProjectName(e.target.value)} placeholder="e.g. Nearby"/></label><label className="discovery-label">DESCRIBE YOUR APP<textarea value={idea} onChange={e=>setIdea(e.target.value)} placeholder="Who uses it, what they do, and the main problem it solves…" rows={5}/></label><div className="discovery-hint">A few sentences are enough. You can refine the design later.</div><button className="button button-primary discovery-next" disabled={busy} onClick={()=>void start()}>{busy?<LoaderCircle className="spin" size={16}/>:<>Continue <ArrowRight size={16}/></>}</button></>
      : done || !question ? <><div className="discovery-step">REVIEW <span>YOUR DESIGN INPUTS</span></div><div className="discovery-icon"><Check size={20}/></div><h1>Ready to sketch your system</h1><p className="discovery-lead">I collected {answers.length} decisions. The plan will reflect these choices and call out any remaining assumptions.</p><label className="discovery-label">PROJECT NAME<input value={projectName} onChange={e=>setProjectName(e.target.value)}/></label><div className="answer-review">{answers.map(a=><div key={a.question_id}><b>{a.question_id.replace(/_/g,' ')}</b><span>{Array.isArray(a.answer)?a.answer.join(', '):String(a.answer)}</span></div>)}</div><button className="button button-primary discovery-next" disabled={busy} onClick={()=>void generate()}>{busy?<><LoaderCircle className="spin" size={16}/> Building your architecture…</>:<>Generate architecture <Sparkles size={16}/></>}</button></>
      : <><div className="discovery-step">QUESTION {answers.length+1} <span>{question.category.toUpperCase()}</span></div><h1>{question.question}</h1><p className="discovery-lead">{question.explanation}</p><div className="discovery-options">{question.options.map((option,i)=><button key={option} type="button" className={!customSelected&&choice.includes(option)||question.multiple&&choice.includes(option)?'discovery-option selected':'discovery-option'} onClick={()=>toggle(option)}><span className={question.multiple?'option-check':'option-radio'}>{choice.includes(option)?'✓':String.fromCharCode(65+i)}</span><span>{option}</span>{choice.includes(option)&&<Check size={16}/>}</button>)}<button type="button" className={customSelected?'discovery-option selected':'discovery-option'} onClick={toggleCustom}><span className={question.multiple?'option-check':'option-radio'}>{customSelected?'✓':customLetter}</span><span>Custom answer (type your own)</span>{customSelected&&<Check size={16}/>}</button>{customSelected&&<label className="discovery-label" style={{marginTop:4}}>YOUR CUSTOM ANSWER<textarea autoFocus rows={2} value={customText} onChange={e=>{setCustomText(e.target.value);if(error)setError('')}} placeholder="Type your specific requirement or constraint…"/></label>}</div><button className="recommend-link" type="button" disabled={busy} onClick={()=>void answer(['Recommend the right starting point'])}>Not sure? Recommend an approach</button><div className="discovery-actions"><button className="text-action" type="button" onClick={()=>{if(answers.length){const prev=answers.slice(0,-1);setAnswers(prev);const previousQuestion=questionTrail[Math.max(0,questionTrail.length-2)];setQuestion(previousQuestion??null);setQuestionTrail(t=>t.slice(0,-1));const last=prev[prev.length-1];const vals=Array.isArray(last?.answer)?last.answer.map(String):last?.answer?[String(last.answer)]:[];const opts=new Set(previousQuestion?.options??[]);const known=vals.filter(v=>opts.has(v));const extra=vals.filter(v=>!opts.has(v));setChoice(known);setCustomSelected(extra.length>0);setCustomText(extra.join(', '));setDone(false);setError('')}else{setStarted(false);setQuestion(null);setChoice([]);setCustomSelected(false);setCustomText('')}}}><ArrowLeft size={15}/> Back</button><button className="button button-primary" type="button" disabled={busy||!canContinue} onClick={()=>void answer()}>{busy?<LoaderCircle className="spin" size={15}/>:<>Next <ArrowRight size={15}/></>}</button></div></>}
      {error&&<div className="discovery-error">{error}</div>}
    </div></section><p className="discovery-foot">Your brief guides the proposal. Review every recommendation before treating it as a production design.</p>
  </main>
}
