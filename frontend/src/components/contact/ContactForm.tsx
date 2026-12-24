import { ArrowRight, CheckCircle2 } from 'lucide-react'
import { useState } from 'react'
import { REPOSITORY_URL } from '../../data/project'
import { Button } from '../common/Button'

// Opens the visitor's email client addressed to VITE_CONTACT_EMAIL. Nothing is sent by Aventra itself.
// Without an address (the default) a form could only fail, so the project repository is offered instead.
export function ContactForm() {
  const [status, setStatus] = useState<string>()
  const contactEmail = import.meta.env.VITE_CONTACT_EMAIL?.trim()
  if (!contactEmail) return <div className="contact-note"><p>This site has no contact address yet. You can reach the project through its public repository on GitHub.</p>
    <Button href={REPOSITORY_URL} size="lg">Open the repository <ArrowRight size={16} aria-hidden="true" /></Button></div>
  const submit = (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    const form = new FormData(event.currentTarget)
    const subject = encodeURIComponent(`Aventra enquiry from ${form.get('name')}`)
    const body = encodeURIComponent(`Name: ${form.get('name')}\nEmail: ${form.get('email')}\n\n${form.get('message')}`)
    window.location.assign(`mailto:${contactEmail}?subject=${subject}&body=${body}`)
    setStatus('Your email client is opening with your message ready to send.')
  }
  return <form className="contact-form" onSubmit={submit}>
    <div className="field-row"><label>Name<input required name="name" autoComplete="name" /></label><label>Email<input required name="email" type="email" autoComplete="email" /></label></div>
    <label>Message<textarea required name="message" rows={5} /></label>
    <button className="button button-primary button-lg" type="submit">Send message <ArrowRight size={16} aria-hidden="true" /></button>
    {status && <p className="form-status is-success" role="status"><CheckCircle2 size={15} aria-hidden="true" /> {status}</p>}
  </form>
}
