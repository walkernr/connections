package api

import (
	"container/list"
	"net"
	"net/http"
	"net/netip"
	"strings"
	"sync"
	"time"
)

func parseNormalizedIP(raw string) (netip.Addr, bool) {
	s := strings.TrimSpace(raw)
	if s == "" {
		return netip.Addr{}, false
	}
	if host, _, err := net.SplitHostPort(s); err == nil {
		s = host
	}
	s = strings.TrimSuffix(strings.TrimPrefix(s, "["), "]")
	addr, err := netip.ParseAddr(s)
	if err != nil || addr.Zone() != "" {
		return netip.Addr{}, false
	}
	return addr.Unmap(), true
}

func matchesTrustedProxy(addr netip.Addr, addrOK bool, rawHost string, allowEntries []string) bool {
	for _, entry := range allowEntries {
		if entry == "" {
			continue
		}
		if entry == "*" {
			return true
		}
		if prefix, err := netip.ParsePrefix(entry); err == nil {
			if addrOK && (prefix.Contains(addr) || (addr.Is4() && prefix.Contains(netip.AddrFrom16(addr.As16())))) {
				return true
			}
			continue
		}
		if allowedAddr, ok := parseNormalizedIP(entry); ok {
			if addrOK && allowedAddr == addr {
				return true
			}
			continue
		}
		if rawHost != "" && entry == rawHost {
			return true
		}
	}
	return false
}

// ExtractClientIP resolves the caller's IP while honoring X-Forwarded-For only from trusted proxies.
// When forwardedAllowIPs contains "*" (e.g. Cloud Run behind Google Front End), it returns the rightmost
// valid IP appended by the edge proxy so clients cannot spoof earlier X-Forwarded-For entries.
// When explicit IPs/CIDRs are configured, it walks all X-Forwarded-For header values from right to left,
// skipping trusted proxies and returning the first untrusted client IP.
func ExtractClientIP(r *http.Request, forwardedAllowIPs string) string {
	remoteHost := strings.TrimSpace(r.RemoteAddr)
	if host, _, err := net.SplitHostPort(remoteHost); err == nil {
		remoteHost = host
	}
	remoteAddr, remoteOK := parseNormalizedIP(remoteHost)

	allow := strings.TrimSpace(forwardedAllowIPs)
	trustAll := false
	var allowEntries []string
	if allow != "" {
		for _, part := range strings.Split(allow, ",") {
			trimmed := strings.TrimSpace(part)
			if trimmed == "" {
				continue
			}
			if trimmed == "*" {
				trustAll = true
			}
			allowEntries = append(allowEntries, trimmed)
		}
	}

	trusted := trustAll || matchesTrustedProxy(remoteAddr, remoteOK, remoteHost, allowEntries)
	if trusted {
		xffValues := r.Header.Values("X-Forwarded-For")
		for vi := len(xffValues) - 1; vi >= 0; vi-- {
			parts := strings.Split(xffValues[vi], ",")
			for i := len(parts) - 1; i >= 0; i-- {
				candidateAddr, ok := parseNormalizedIP(parts[i])
				if !ok {
					continue
				}
				candidateStr := candidateAddr.String()
				if trustAll || !matchesTrustedProxy(candidateAddr, true, candidateStr, allowEntries) {
					return candidateStr
				}
			}
		}
	}
	if remoteOK {
		return remoteAddr.String()
	}
	if remoteHost == "" {
		return "unknown"
	}
	return remoteHost
}

type rateBucket struct {
	key        string
	timestamps []time.Time
}

// SlidingWindowRateLimiter is a thread-safe, bounded-memory sliding window counter.
type SlidingWindowRateLimiter struct {
	mu          sync.Mutex
	maxRequests int
	window      time.Duration
	maxKeys     int
	order       *list.List
	items       map[string]*list.Element
}

// NewSlidingWindowRateLimiter creates a limiter allowing maxRequests per window for up to maxKeys keys.
func NewSlidingWindowRateLimiter(maxRequests int, window time.Duration, maxKeys int) *SlidingWindowRateLimiter {
	if maxRequests < 1 {
		maxRequests = 1
	}
	if window < time.Second {
		window = time.Second
	}
	if maxKeys < 100 {
		maxKeys = 100
	}
	return &SlidingWindowRateLimiter{
		maxRequests: maxRequests,
		window:      window,
		maxKeys:     maxKeys,
		order:       list.New(),
		items:       make(map[string]*list.Element),
	}
}

// Check records an attempt for key and returns (allowed, retryAfterSeconds).
func (l *SlidingWindowRateLimiter) Check(key string) (bool, int) {
	l.mu.Lock()
	defer l.mu.Unlock()

	now := time.Now()
	cutoff := now.Add(-l.window)

	var bucket *rateBucket
	if elem, ok := l.items[key]; ok {
		l.order.MoveToBack(elem)
		bucket = elem.Value.(*rateBucket)
	} else {
		for l.order.Len() >= l.maxKeys {
			oldest := l.order.Front()
			if oldest == nil {
				break
			}
			oldBucket := oldest.Value.(*rateBucket)
			delete(l.items, oldBucket.key)
			l.order.Remove(oldest)
		}
		bucket = &rateBucket{key: key}
		elem := l.order.PushBack(bucket)
		l.items[key] = elem
	}

	drop := 0
	for drop < len(bucket.timestamps) && !bucket.timestamps[drop].After(cutoff) {
		drop++
	}
	if drop > 0 {
		bucket.timestamps = append([]time.Time(nil), bucket.timestamps[drop:]...)
	}

	if len(bucket.timestamps) >= l.maxRequests {
		wait := bucket.timestamps[0].Add(l.window).Sub(now)
		retryAfter := int(wait.Seconds()) + 1
		if retryAfter < 1 {
			retryAfter = 1
		}
		return false, retryAfter
	}

	bucket.timestamps = append(bucket.timestamps, now)
	return true, 0
}

// ConcurrentUserGuard caps concurrent long-running operations per user key.
type ConcurrentUserGuard struct {
	mu            sync.Mutex
	maxConcurrent int
	active        map[string]int
}

// NewConcurrentUserGuard allocates a guard allowing at most maxConcurrent active operations per key.
func NewConcurrentUserGuard(maxConcurrent int) *ConcurrentUserGuard {
	if maxConcurrent < 1 {
		maxConcurrent = 1
	}
	return &ConcurrentUserGuard{
		maxConcurrent: maxConcurrent,
		active:        make(map[string]int),
	}
}

// TryAcquire reserves a slot for key and returns false if already at capacity.
func (g *ConcurrentUserGuard) TryAcquire(key string) bool {
	g.mu.Lock()
	defer g.mu.Unlock()
	if g.active[key] >= g.maxConcurrent {
		return false
	}
	g.active[key]++
	return true
}

// Release frees a previously acquired slot for key.
func (g *ConcurrentUserGuard) Release(key string) {
	g.mu.Lock()
	defer g.mu.Unlock()
	if g.active[key] <= 1 {
		delete(g.active, key)
	} else {
		g.active[key]--
	}
}
