-- Compare-and-delete: remove KEYS[1] only if it still holds ARGV[1].
-- Used to release an idempotency lock without deleting a lock that expired and was
-- re-acquired by another request in the meantime.
if redis.call('GET', KEYS[1]) == ARGV[1] then
  return redis.call('DEL', KEYS[1])
end
return 0
