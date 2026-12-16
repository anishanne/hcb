# frozen_string_literal: true

require "rails_helper"

RSpec.describe SessionsHelper, type: :helper do
  describe "#sign_in" do
    it "remembers the browser after signing out" do
      helper.sign_in(user: create(:user))
      expect(helper.cookies[:hcb_signed_in_before]).to eq("1")

      helper.sign_out
      expect(helper.cookies[:session_token]).to be_nil
      expect(helper.cookies[:hcb_signed_in_before]).to eq("1")
    end

    it "does not remember an impersonated login" do
      allow(helper).to receive(:current_user).and_return(create(:user, :make_admin))
      helper.sign_in(user: create(:user), impersonate: true)

      expect(helper.cookies[:hcb_signed_in_before]).to be_nil
    end

    it "does not remember anonymous or unverified sessions" do
      helper.create_session
      expect(helper.cookies[:hcb_signed_in_before]).to be_nil

      helper.create_session(user: create(:user, verified: false))
      expect(helper.cookies[:hcb_signed_in_before]).to be_nil
    end
  end

  describe "#organizer_signed_in?" do
    let(:event) { create(:event) }

    def sign_in_as(user)
      allow(helper).to receive_messages(signed_in?: true, current_user: user)
    end

    it "gives auditors reader access no matter which role was checked first", :aggregate_failures do
      sign_in_as(create(:user, :make_auditor))

      expect(helper.organizer_signed_in?(event, as: :member)).to be(false)
      expect(helper.organizer_signed_in?(event)).to be(true)
    end

    it "gives admins member access no matter which role was checked first", :aggregate_failures do
      sign_in_as(create(:user, :make_admin))

      expect(helper.organizer_signed_in?(event, as: :manager)).to be(false)
      expect(helper.organizer_signed_in?(event, as: :member)).to be(true)
    end

    it "doesn't let a staff check leak access to someone without a role", :aggregate_failures do
      sign_in_as(create(:user))

      expect(helper.organizer_signed_in?(event)).to be(false)
      expect(helper.organizer_signed_in?(event, as: :member)).to be(false)
    end

    context "in a sub-organization" do
      let(:parent) { create(:event) }
      let(:event) { create(:event, parent:) }
      let(:user) { create(:user) }

      before { sign_in_as(user) }

      it "doesn't give a parent organization's members member access", :aggregate_failures do
        create(:organizer_position, event: parent, user:, role: :member)

        expect(helper.organizer_signed_in?(event)).to be(true)
        expect(helper.organizer_signed_in?(event, as: :member)).to be(false)
      end

      it "gives a parent organization's managers member access" do
        create(:organizer_position, event: parent, user:, role: :manager)

        expect(helper.organizer_signed_in?(event, as: :member)).to be(true)
      end
    end
  end

  describe "#restricted_detail_label" do
    it "asks logged-out visitors to sign in" do
      allow(helper).to receive(:signed_in?).and_return(false)
      expect(helper.restricted_detail_label).to eq("Sign in to view")
    end

    it "tells signed-in non-members the detail is for members" do
      allow(helper).to receive(:signed_in?).and_return(true)
      expect(helper.restricted_detail_label).to eq("Members only")
    end
  end
end
