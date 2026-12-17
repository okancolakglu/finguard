-- Sliding-window rate limit over a sorted set, as one atomic step.
-- KEYS[1]  sorted set of accepted requests (score = acceptance time in ms)
-- ARGV[1]  now (ms)   ARGV[2]  window (ms)   ARGV[3]  limit   ARGV[4]  unique member
-- Returns {allowed (0/1), remaining, reset_at_ms}; reset_at_ms is when the oldest
-- accepted request leaves the window, i.e. when the next slot frees up.
local key = KEYS[1]
local now = tonumber(ARGV[1])
local window = tonumber(ARGV[2])
local limit = tonumber(ARGV[3])

redis.call('ZREMRANGEBYSCORE', key, '-inf', now - window)
local count = redis.call('ZCARD', key)
local allowed = 0
if count < limit then
  redis.call('ZADD', key, now, ARGV[4])
  count = count + 1
  allowed = 1
end
redis.call('PEXPIRE', key, window)

local reset_at = now + window
local oldest = redis.call('ZRANGE', key, 0, 0, 'WITHSCORES')
if oldest[2] then
  reset_at = tonumber(oldest[2]) + window
end
return {allowed, limit - count, reset_at}
