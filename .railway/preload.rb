# Preview hardening, loaded via RUBYOPT so the deployed checkout stays untouched.
require "active_support"
ActiveSupport.on_load(:before_initialize) do |app|
  app.config.active_record.migration_error = false # don't 500 over pending migrations
  app.config.consider_all_requests_local = false # public: no debug pages, so no web-console either
end
ActiveSupport.on_load(:after_initialize) do
  Rack::MiniProfiler.config.enabled = false if defined?(Rack::MiniProfiler)
end
