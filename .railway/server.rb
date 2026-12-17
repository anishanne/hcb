# Load gems while Postgres wakes. Rails initializers may read the database,
# so they must wait for the schema and seed data to be ready.
started = ENV.fetch("PREVIEW_BOOT_AT").to_f
database = Process.spawn("bash", File.join(__dir__, "prepare-db.sh"))
require_relative "preload"

ActiveSupport.on_load(:before_initialize) do
  gems_loaded = Time.now.to_f
  abort "[railway] database setup failed" unless Process.wait2(database).last.success?

  puts format("[railway] loaded gems in %.3fs, waited %.3fs for schema", gems_loaded - started, Time.now.to_f - gems_loaded)
  $stdout.flush
end

ActiveSupport.on_load(:after_initialize) do
  puts format("[railway] initialized Rails after %.3fs (GC %.3fs)", Time.now.to_f - started, GC.stat(:time) / 1000.0)
  $stdout.flush
end
