import { Controller } from '@hotwired/stimulus'

export default class extends Controller {
  static targets = ['dialog', 'error']

  connect() {
    if (
      this.dialogTarget.dataset.showOnLoad === 'true' ||
      location.hash === '#email'
    ) {
      this.dialogTarget.showModal()
    }
  }

  open(event) {
    if (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return

    this.dialogTarget.showModal()
    event.preventDefault()
  }

  close() {
    this.dialogTarget.close()
  }

  invalid(event) {
    const email = event.target
    if (email.type !== 'email') return

    event.preventDefault()
    email.setAttribute('aria-invalid', 'true')
    this.errorTarget.textContent = email.validity.valueMissing
      ? 'Enter your email address.'
      : 'Enter a valid email address, like you@example.com.'
    email.focus()
  }

  clearError(event) {
    event.target.removeAttribute('aria-invalid')
    this.errorTarget.textContent = ''
  }
}
