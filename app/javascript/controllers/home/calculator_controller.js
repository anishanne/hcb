import { Controller } from '@hotwired/stimulus'

const dollars = new Intl.NumberFormat('en-US', {
  style: 'currency',
  currency: 'USD',
  maximumFractionDigits: 0,
})

function range([low, high]) {
  if (low === high) return dollars.format(low)
  return dollars.format(low) + (low < 0 ? ' to ' : ' – ') + dollars.format(high)
}

// First-year costs match the fee, setup and overhead assumptions in the table.
function estimate(raised) {
  const fee = Math.round(raised * 0.07)
  return {
    fee,
    net: raised - fee,
    other: [raised * 0.85, raised * 0.92],
    nonprofit: [raised * 0.7 - 15000, raised * 0.8 - 5000],
  }
}

export default class extends Controller {
  static targets = [
    'budget',
    'raised',
    'example',
    'fee',
    'net',
    'other',
    'minimum',
    'nonprofit',
    'status',
    'preset',
  ]

  connect() {
    this.compute()
  }

  preset({ currentTarget }) {
    this.budgetTarget.value = currentTarget.dataset.budget
    this.compute()
    this.announce()
  }

  compute() {
    const input = this.budgetTarget
    const raised = input.valueAsNumber
    const { fee, net, other, nonprofit } = estimate(raised)
    const amount = dollars.format(raised)
    const progress = (raised - input.min) / (input.max - input.min)
    input.style.setProperty('--progress', `${100 * progress}%`)
    input.setAttribute('aria-valuetext', amount)
    this.raisedTarget.textContent = amount
    this.exampleTarget.textContent = amount
    this.feeTarget.textContent = dollars.format(fee)
    this.netTarget.textContent = dollars.format(net)
    this.otherTarget.textContent = range(other)
    this.minimumTarget.textContent =
      raised === 0
        ? 'A minimum fee may apply even at $0.'
        : 'A minimum fee may apply.'
    this.minimumTarget.classList.toggle('is-caution', raised === 0)
    this.nonprofitTarget.replaceChildren(
      this.balance(nonprofit[0]),
      nonprofit[0] < 0 ? ' to ' : ' – ',
      this.balance(nonprofit[1])
    )
    for (const button of this.presetTargets) {
      button.setAttribute(
        'aria-pressed',
        String(Number(button.dataset.budget) === raised)
      )
    }
  }

  balance(amount) {
    const span = document.createElement('span')
    span.textContent = dollars.format(amount).replace('-', '−')
    span.classList.toggle('is-neg', amount < 0)
    return span
  }

  announce() {
    this.statusTarget.textContent = [
      `If you raise ${this.raisedTarget.textContent}, you keep an estimated ${this.netTarget.textContent} with HCB`,
      `or ${this.otherTarget.textContent} with another fiscal sponsor in year one.`,
      this.minimumTarget.textContent,
      `With a new nonprofit, you keep ${this.nonprofitTarget.textContent}.`,
    ].join(' ')
  }
}
