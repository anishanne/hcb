# Load gems while Postgres wakes. Rails initializers may read the database,
# so they must wait for the schema and seed data to be ready.
started = ENV.fetch("PREVIEW_BOOT_AT").to_f
ruby_started = Time.now.to_f
database = Process.spawn("bash", File.join(__dir__, "prepare-db.sh"))
require_relative "preload"
preloaded = Time.now.to_f

ActiveSupport.on_load(:before_initialize) do
  gems_loaded = Time.now.to_f
  cpu = Process.times
  abort "[railway] database setup failed" unless Process.wait2(database).last.success?
  schema_wait = Time.now.to_f - gems_loaded

  puts format("[railway] Ruby %.3fs, preload %.3fs, CPU through gem loading %.3fs user / %.3fs system",
              ruby_started - started, preloaded - ruby_started, cpu.utime, cpu.stime)
  puts format("[railway] loaded gems in %.3fs, waited %.3fs for schema", gems_loaded - started, schema_wait)
  $stdout.flush
end

ActiveSupport.on_load(:after_initialize) do
  puts format("[railway] initialized Rails after %.3fs (GC %.3fs)", Time.now.to_f - started, GC.stat(:time) / 1000.0)
  $stdout.flush
end
