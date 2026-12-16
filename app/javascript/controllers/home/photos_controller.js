import { Controller } from '@hotwired/stimulus'

export default class extends Controller {
  toggleFreeze({ currentTarget: card }) {
    const frozen = card.getAttribute('aria-pressed') === 'true'
    card.setAttribute('aria-pressed', String(!frozen))
  }

  peek(event) {
    const photo = event.target.closest('.hcb-objects > div')
    if (!photo || matchMedia('(prefers-reduced-motion: reduce)').matches) return

    this.reset()
    this.photo = photo
    photo.classList.add('is-peeking')
    if (event.pointerType !== 'mouse') {
      this.timer = setTimeout(() => this.reset(), 1500)
    }
  }

  leave(event) {
    if (event.pointerType === 'mouse') this.reset()
  }

  reset() {
    clearTimeout(this.timer)
    this.photo?.classList.remove('is-peeking')
  }

  disconnect() {
    this.reset()
  }
}
