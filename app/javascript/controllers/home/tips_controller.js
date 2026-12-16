import { Controller } from '@hotwired/stimulus'

export default class extends Controller {
  connect() {
    this.events = new AbortController()
    const { signal } = this.events
    const q = selector => this.element.querySelector(selector)
    const results = q('.hcb-kept')
    let activeTip
    function closeTips() {
      if (!activeTip) return
      activeTip.classList.remove('is-open')
      activeTip.querySelector('button').setAttribute('aria-expanded', 'false')
      activeTip = null
    }
    function openTip(w) {
      if (activeTip !== w) closeTips()
      activeTip = w
      const pop = w.querySelector('.hcb-tip-pop')
      const box = w.closest('dl, table').getBoundingClientRect()
      const trigger = w.getBoundingClientRect()
      pop.style.setProperty('--tip-width', box.width + 'px')
      const center = trigger.left + trigger.width / 2
      const left = Math.max(
        box.left,
        Math.min(center - pop.offsetWidth / 2, box.right - pop.offsetWidth)
      )
      pop.style.setProperty('--offset', left - trigger.left + 'px')
      pop.style.setProperty('--pointer', center - left + 'px')
      w.classList.toggle(
        'below',
        innerHeight - trigger.bottom > pop.offsetHeight + 16
      )
      w.classList.add('is-open')
      w.querySelector('button').setAttribute('aria-expanded', 'true')
    }
    this.element.querySelectorAll('.hcb-tip-wrap').forEach(w => {
      const btn = w.querySelector('button')
      w.addEventListener(
        'pointerenter',
        e => {
          if (e.pointerType === 'mouse') openTip(w)
        },
        { signal }
      )
      w.addEventListener(
        'pointerleave',
        e => {
          if (e.pointerType === 'mouse' && activeTip === w) closeTips()
        },
        { signal }
      )
      btn.addEventListener(
        'focus',
        () => {
          if (btn.matches(':focus-visible')) openTip(w)
        },
        { signal }
      )
      btn.addEventListener(
        'blur',
        () => {
          if (activeTip === w) closeTips()
        },
        { signal }
      )
      btn.addEventListener(
        'click',
        e => {
          if (activeTip === w && e.detail !== 0 && e.pointerType !== 'mouse')
            closeTips()
          else openTip(w)
        },
        { signal }
      )
    })
    const tipResize = (this.resize = new ResizeObserver(() => {
      if (activeTip) openTip(activeTip)
    }))
    tipResize.observe(results)
    tipResize.observe(q('#comparison table'))
    document.addEventListener(
      'click',
      e => {
        if (!activeTip?.contains(e.target)) closeTips()
      },
      { signal }
    )
    document.addEventListener(
      'keydown',
      e => {
        if (e.key === 'Escape') closeTips()
      },
      { signal }
    )
  }

  disconnect() {
    this.events.abort()
    this.resize.disconnect()
  }
}
