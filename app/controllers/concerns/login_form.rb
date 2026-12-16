# frozen_string_literal: true

module LoginForm
  private

  def prepare_login_form
    referral_link = Referral::Link.find_by(slug: params[:referral]) if params[:referral].present?
    @login = Login.new(state: { return_to: url_from(params[:return_to]), purpose: params[:purpose] }, referral_link:)

    @prefill_email = params[:email].presence || current_user(allow_unverified: true)&.email.presence
    @signup = params[:signup] == "true"
  end
end
