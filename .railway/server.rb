# Load gems while Postgres wakes. Rails initializers may read the database,
# so they must wait for the schema and seed data to be ready.
started = ENV.fetch("PREVIEW_BOOT_AT").to_f
ruby_started = Time.now.to_f
database = Process.spawn("bash", File.join(__dir__, "prepare-db.sh"))
require_relative "preload"
preloaded = Time.now.to_f

host = ENV.fetch("PREVIEW_GATE_HOST")
ActiveSupport.on_load(:before_initialize) do |app|
  # Railway terminates HTTPS before Caddy reaches Puma. Only accept the preview host.
  app.config.hosts.replace([host])
  app.config.assume_ssl = true
  app.config.force_ssl = true
  app.config.ssl_options = { hsts: false }
  app.middleware.delete(WebConsole::Middleware) if defined?(WebConsole::Middleware)

  gems_loaded = Time.now.to_f
  cpu = Process.times
  abort "[railway] database setup failed" unless Process.wait2(database).last.success?
  schema_wait = Time.now.to_f - gems_loaded

  puts format("[railway] Ruby %.3fs, preload %.3fs, CPU through gem loading %.3fs user / %.3fs system",
              ruby_started - started, preloaded - ruby_started, cpu.utime, cpu.stime)
  puts format("[railway] loaded gems in %.3fs, waited %.3fs for schema", gems_loaded - started, schema_wait)
  $stdout.flush
end

ActiveSupport.on_load(:after_initialize) do |app|
  puts format("[railway] initialized Rails after %.3fs (GC %.3fs)", Time.now.to_f - started, GC.stat(:time) / 1000.0)
  $stdout.flush

  app.routes.default_url_options.merge!(host: host, protocol: "https")
  app.config.action_mailer.default_url_options.merge!(host: host, protocol: "https")
  WebAuthn.configure { |config| config.allowed_origins = ["https://#{host}"] }

  # config.ru runs this hook before Puma listens. Warm the real login through
  # Rack without a second server, a polling process or a request to GitHub.
  app.server do
    response = Rack::MockRequest.new(app).get("https://#{host}/users/auth",
                                              "HTTP_HOST" => host, "REMOTE_ADDR" => "127.0.0.1")
    puts format("[railway] warm-up HTTP %d after %.3fs", response.status, Time.now.to_f - started)
    $stdout.flush
  rescue StandardError => e
    # A broken login should still be debuggable. Caddy checks it again on demand.
    warn "[railway] warm-up failed: #{e.class}"
  end
end
