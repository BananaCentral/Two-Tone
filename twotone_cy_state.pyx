# cython: language_level=3
"""Compact Cython state used by outcome-only battles."""
from fractions import Fraction
from functools import lru_cache
from libc.stdint cimport uint32_t
from cpython.mem cimport PyMem_Malloc, PyMem_Realloc, PyMem_Free
from cpython.ref cimport PyObject, Py_INCREF, Py_DECREF
from cpython.dict cimport PyDict_GetItemWithError
from cpython.long cimport PyLong_AsLongLong
from operator import index as _index
import random as _random
cdef object engine = None
cdef object _battle_type = None
cdef object _phase1_type = None
cdef object rune_module = None
cdef object enemy_module = None


cdef inline long long _round_signed_ratio(long long n, long long d) noexcept:
    # Inputs are bounded before entering native arithmetic.
    if n < 0:
        return -((-n + d // 2) // d)
    return (n + d // 2) // d


cdef inline bint _tuning_integer(object table, object row_key, object field,
                                 long long* result) except -1:
    """Read live balance settings without allocating intermediate values."""
    cdef PyObject* row
    cdef PyObject* value
    cdef object number
    if type(table) is not dict:
        return False
    row = PyDict_GetItemWithError(table, row_key)
    if row == NULL or type(<object>row) is not dict:
        return False
    value = PyDict_GetItemWithError(<object>row, field)
    if value == NULL:
        return False
    number = <object>value
    if type(number) is not int or not -1000000 <= number <= 1000000:
        return False
    result[0] = PyLong_AsLongLong(number)
    return True


cdef class NativeEffectVector:
    """An ordered native buffer of effect references."""
    cdef PyObject** _data
    cdef Py_ssize_t _size, _capacity

    def __cinit__(self):
        self._data = NULL
        self._size = self._capacity = 0

    def __init__(self, values=()):
        for value in values:
            self.append(value)

    def __dealloc__(self):
        cdef Py_ssize_t i
        for i in range(self._size):
            Py_DECREF(<object>self._data[i])
        PyMem_Free(self._data)

    cdef inline object _at(self, Py_ssize_t i):
        return <object>self._data[i]

    cdef void _append(self, object value) except *:
        cdef PyObject** data
        cdef Py_ssize_t capacity
        if self._size == self._capacity:
            if self._capacity > 1152921504606846975 // sizeof(PyObject*):
                raise MemoryError()
            capacity = max(4, self._capacity * 2)
            data = <PyObject**>PyMem_Realloc(self._data, capacity * sizeof(PyObject*))
            if data == NULL:
                raise MemoryError()
            self._data = data
            self._capacity = capacity
        Py_INCREF(value)
        self._data[self._size] = <PyObject*>value
        self._size += 1

    cdef object _pop(self, Py_ssize_t i):
        cdef object value
        cdef Py_ssize_t j
        if i < 0:
            i += self._size
        if i < 0 or i >= self._size:
            raise IndexError("pop index out of range")
        value = self._at(i)
        Py_DECREF(<object>self._data[i])
        for j in range(i, self._size - 1):
            self._data[j] = self._data[j + 1]
        self._size -= 1
        return value

    def append(self, value):
        self._append(value)

    def pop(self, index=-1):
        return self._pop(_index(index))

    def remove(self, value):
        cdef Py_ssize_t i
        cdef object item
        for i in range(self._size):
            item = self._at(i)
            if item is value or item == value:
                self._pop(i)
                return
        raise ValueError("list.remove(x): x not in list")

    def index(self, value):
        cdef Py_ssize_t i
        cdef object item
        for i in range(self._size):
            item = self._at(i)
            if item is value or item == value:
                return i
        raise ValueError("value is not in sequence")

    def clear(self):
        while self._size:
            self._pop(self._size - 1)

    def __len__(self):
        return self._size

    def __getitem__(self, index):
        cdef Py_ssize_t i
        if isinstance(index, slice):
            return [self._at(i) for i in range(*index.indices(self._size))]
        i = _index(index)
        if i < 0:
            i += self._size
        if i < 0 or i >= self._size:
            raise IndexError("list index out of range")
        return self._at(i)

    def __iter__(self):
        return _NativeVectorIterator(self)

    def __richcmp__(self, other, int op):
        if op != 2 and op != 3:
            return NotImplemented
        equal = list(self) == (list(other) if isinstance(other, NativeEffectVector) else other)
        return equal if op == 2 else not equal


cdef class _NativeVectorIterator:
    cdef NativeEffectVector _vector
    cdef Py_ssize_t _index

    def __cinit__(self, NativeEffectVector vector):
        self._vector = vector
        self._index = 0

    def __iter__(self):
        return self

    def __next__(self):
        if self._index >= self._vector._size:
            raise StopIteration
        value = self._vector._at(self._index)
        self._index += 1
        return value


_MISSING_EFFECT = object()


cdef class NativeEffectMap:
    """Insertion-ordered native storage for the small maps on each unit."""
    cdef NativeEffectVector _keys, _values
    cdef Py_ssize_t* _slots
    cdef Py_ssize_t _mask

    def __cinit__(self):
        self._keys = NativeEffectVector()
        self._values = NativeEffectVector()
        self._slots = NULL
        self._mask = 0

    def __init__(self, values=()):
        for key, value in values.items() if hasattr(values, "items") else values:
            self[key] = value

    def __dealloc__(self):
        PyMem_Free(self._slots)

    cdef void _reindex(self, Py_ssize_t capacity) except *:
        cdef Py_ssize_t* slots
        cdef Py_ssize_t i, slot, mask = capacity - 1
        slots = <Py_ssize_t*>PyMem_Realloc(self._slots, capacity * sizeof(Py_ssize_t))
        if slots == NULL:
            raise MemoryError()
        self._slots = slots
        self._mask = mask
        for i in range(capacity):
            slots[i] = 0
        for i in range(self._keys._size):
            slot = hash(self._keys._at(i)) & mask
            while slots[slot]:
                slot = (slot + 1) & mask
            slots[slot] = i + 1

    cdef Py_ssize_t _find(self, object key) except -2:
        cdef Py_ssize_t i, slot, h = hash(key)
        cdef object item
        if self._slots == NULL:
            return -1
        slot = h & self._mask
        while self._slots[slot]:
            i = self._slots[slot] - 1
            item = self._keys._at(i)
            if item is key or item == key:
                return i
            slot = (slot + 1) & self._mask
        return -1

    def __len__(self):
        return self._keys._size

    def __iter__(self):
        return iter(self._keys)

    def __contains__(self, key):
        return self._find(key) >= 0

    def __getitem__(self, key):
        cdef Py_ssize_t i = self._find(key)
        if i < 0:
            raise KeyError(key)
        return self._values._at(i)

    def __setitem__(self, key, value):
        cdef Py_ssize_t i = self._find(key)
        cdef Py_ssize_t slot
        cdef PyObject* old
        if i < 0:
            if self._slots == NULL or (self._keys._size + 1) * 2 > self._mask + 1:
                self._reindex(8 if self._slots == NULL else (self._mask + 1) * 2)
            self._keys._append(key)
            try:
                self._values._append(value)
            except:
                self._keys._pop(self._keys._size - 1)
                raise
            slot = hash(key) & self._mask
            while self._slots[slot]:
                slot = (slot + 1) & self._mask
            self._slots[slot] = self._keys._size
        else:
            old = self._values._data[i]
            Py_INCREF(value)
            self._values._data[i] = <PyObject*>value
            Py_DECREF(<object>old)

    def __delitem__(self, key):
        cdef Py_ssize_t i = self._find(key)
        if i < 0:
            raise KeyError(key)
        self._delete_at(i)

    cdef void _delete_at(self, Py_ssize_t i) except *:
        self._keys._pop(i)
        self._values._pop(i)
        self._reindex(self._mask + 1)

    cdef void _replace_at(self, Py_ssize_t i, object value) except *:
        cdef PyObject* old = self._values._data[i]
        Py_INCREF(value)
        self._values._data[i] = <PyObject*>value
        Py_DECREF(<object>old)

    def get(self, key, default=None):
        cdef Py_ssize_t i = self._find(key)
        return default if i < 0 else self._values._at(i)

    def pop(self, key, default=_MISSING_EFFECT):
        cdef Py_ssize_t i = self._find(key)
        if i < 0:
            if default is _MISSING_EFFECT:
                raise KeyError(key)
            return default
        self._keys._pop(i)
        value = self._values._pop(i)
        self._reindex(self._mask + 1)
        return value

    def clear(self):
        cdef Py_ssize_t i
        self._keys.clear()
        self._values.clear()
        if self._slots != NULL:
            for i in range(self._mask + 1):
                self._slots[i] = 0

    def keys(self):
        return list(self._keys)

    def values(self):
        return list(self._values)

    def items(self):
        return [(self._keys._at(i), self._values._at(i)) for i in range(self._keys._size)]

    def copy(self):
        return dict(self.items())

    def __richcmp__(self, other, int op):
        if op != 2 and op != 3:
            return NotImplemented
        equal = self.copy() == (other.copy() if isinstance(other, NativeEffectMap) else other)
        return equal if op == 2 else not equal


cdef inline object _map_at(object mapping, object key):
    cdef NativeEffectMap native
    cdef Py_ssize_t i
    if type(mapping) is NativeEffectMap:
        native = <NativeEffectMap>mapping
        i = native._find(key)
        if i < 0:
            raise KeyError(key)
        return native._values._at(i)
    return mapping[key]


cdef inline object _map_get(object mapping, object key):
    cdef NativeEffectMap native
    cdef Py_ssize_t i
    if type(mapping) is NativeEffectMap:
        native = <NativeEffectMap>mapping
        i = native._find(key)
        return None if i < 0 else native._values._at(i)
    return mapping.get(key)


cdef class NativeEffectSet:
    cdef NativeEffectMap _entries

    def __cinit__(self):
        self._entries = NativeEffectMap()

    def add(self, value):
        self._entries[value] = None

    def clear(self):
        self._entries.clear()

    def __contains__(self, value):
        return value in self._entries

    def __len__(self):
        return len(self._entries)

    def __iter__(self):
        return iter(self._entries)

    def __richcmp__(self, other, int op):
        if op != 2 and op != 3:
            return NotImplemented
        equal = set(self) == (set(other) if isinstance(other, NativeEffectSet) else other)
        return equal if op == 2 else not equal


cdef class _DamageAmounts:
    cdef long long applied, absorbed

    cdef object mapping(self):
        return {"applied": self.applied, "shield_absorbed": self.absorbed}


cdef object _damage_amount(object applied, object absorbed):
    cdef _DamageAmounts result
    if (type(applied) is int and type(absorbed) is int
            and -1152921504606846976 <= applied <= 1152921504606846976
            and -1152921504606846976 <= absorbed <= 1152921504606846976):
        result = _DamageAmounts.__new__(_DamageAmounts)
        result.applied = applied
        result.absorbed = absorbed
        return result
    return {"applied": applied, "shield_absorbed": absorbed}


cdef struct NativeEventCore:
    long long applied, absorbed
    bint native_damage, damage_tags, action_tags, critical


cdef class _CompactEvent:
    """Store compact event fields until a consumer requests a dictionary."""
    cdef object event_id, event_type, mechanic_id, actor_id, target_id
    cdef object tags, amount, caused_by, _mapping
    cdef object damage_type, target_side, target_shape, distribution
    cdef NativeEventCore _core

    cdef object mapping(self):
        if self._mapping is None:
            if self._core.native_damage:
                amount = {"applied": self._core.applied, "shield_absorbed": self._core.absorbed}
            else:
                amount = ((<_DamageAmounts>self.amount).mapping()
                          if type(self.amount) is _DamageAmounts else self.amount)
            tags = self.tags
            if self._core.damage_tags:
                tags = ["domain.health", "effect.damage", f"damage.{self.damage_type}",
                        "metric.hp_loss", f"target.{self.target_side}",
                        *(["effect.critical"] if self._core.critical else []),
                        f"target.{self.target_shape}", f"distribution.{self.distribution}"]
            elif self._core.action_tags:
                tags = ["trigger.action", f"damage.{self.damage_type}",
                        f"target.{self.target_shape}", f"distribution.{self.distribution}"]
            self._mapping = {"event_id": self.event_id, "event_type": self.event_type,
                             "mechanic_id": self.mechanic_id, "actor_id": self.actor_id,
                             "target_id": self.target_id, "tags": tags,
                             "amount": amount, "caused_by": self.caused_by}
        return self._mapping


cdef class NativeEventLog:
    """Internal compact log with list-compatible reads and lazy event mappings."""
    cdef NativeEffectVector _records

    def __cinit__(self):
        self._records = NativeEffectVector()

    cdef void append_record(self, object event_id, object event_type, object mechanic_id,
                            object actor_id, object target_id, object tags,
                            object amount, object caused_by) except *:
        cdef _CompactEvent record = _CompactEvent.__new__(_CompactEvent)
        record.event_id = event_id
        record.event_type = event_type
        record.mechanic_id = mechanic_id
        record.actor_id = actor_id
        record.target_id = target_id
        record.tags = tags
        record.amount = amount
        record.caused_by = caused_by
        self._records._append(record)

    def append(self, event):
        self._records._append(event)

    def __len__(self):
        return len(self._records)

    def __getitem__(self, index):
        cdef object record
        if isinstance(index, slice):
            return [self[i] for i in range(*index.indices(len(self._records)))]
        record = self._records[index]
        if isinstance(record, _CompactEvent):
            return (<_CompactEvent>record).mapping()
        return record

    def __iter__(self):
        for i in range(len(self._records)):
            yield self[i]


cdef object _emit_compact_damage(object battle, object mechanic_id, object actor_id,
                                 object target_id, object damage_type, object side,
                                 bint critical, object shape, object distribution,
                                 object applied, object absorbed, object action_id):
    cdef object ids, event_id
    cdef NativeEventLog log = <NativeEventLog>battle._event_log
    cdef _CompactEvent record = _CompactEvent.__new__(_CompactEvent)
    _add_battle_sequence(battle, 1)
    ids = engine._EVENT_IDS
    event_id = ids[battle.sequence] if battle.sequence < len(ids) else f"evt_{battle.sequence:05d}"
    record.event_id = event_id
    record.event_type = "health.damage"
    record.mechanic_id = mechanic_id
    record.actor_id = actor_id
    record.target_id = target_id
    record._core.damage_tags = True
    record.damage_type = damage_type
    record.target_side = side
    record._core.critical = critical
    record.target_shape = shape
    record.distribution = distribution
    if (type(applied) is int and type(absorbed) is int
            and -1152921504606846976 <= applied <= 1152921504606846976
            and -1152921504606846976 <= absorbed <= 1152921504606846976):
        record._core.native_damage = True
        record._core.applied = applied
        record._core.absorbed = absorbed
    else:
        record.amount = _damage_amount(applied, absorbed)
    record.caused_by = [action_id]
    log._records._append(record)
    return event_id


cdef object _emit_compact_action(object battle, object mechanic_id, object actor_id,
                                 object damage_type, object shape, object distribution,
                                 object caused_by):
    cdef NativeEventLog log = <NativeEventLog>battle._event_log
    cdef _CompactEvent record = _CompactEvent.__new__(_CompactEvent)
    cdef object ids, event_id
    _add_battle_sequence(battle, 1)
    ids = engine._EVENT_IDS
    event_id = ids[battle.sequence] if battle.sequence < len(ids) else f"evt_{battle.sequence:05d}"
    record.event_id = event_id
    record.event_type = "action.resolved"
    record.mechanic_id = mechanic_id
    record.actor_id = actor_id
    record._core.action_tags = True
    record.damage_type = damage_type
    record.target_shape = shape
    record.distribution = distribution
    record.amount = {}
    record.caused_by = caused_by or []
    log._records._append(record)
    return event_id


cdef object _find_action_event(object log_obj, Py_ssize_t start, object actor_id, object suffix):
    cdef NativeEventLog log
    cdef _CompactEvent event
    cdef object record, mapping
    cdef Py_ssize_t i
    if type(log_obj) is NativeEventLog:
        log = <NativeEventLog>log_obj
        for i in range(start, log._records._size):
            record = log._records._at(i)
            if record is engine._OMITTED_EVENT:
                continue
            if type(record) is _CompactEvent and (<_CompactEvent>record)._mapping is None:
                event = <_CompactEvent>record
                if (event.event_type == "action.resolved" and event.actor_id == actor_id
                        and (suffix is None or event.mechanic_id.endswith(suffix))):
                    return event.event_id
                continue
            mapping = (<_CompactEvent>record).mapping() if type(record) is _CompactEvent else record
            if (mapping["event_type"] == "action.resolved" and mapping["actor_id"] == actor_id
                    and (suffix is None or mapping["mechanic_id"].endswith(suffix))):
                return mapping["event_id"]
        return None
    return next((e["event_id"] for e in log_obj[start:]
                 if e["event_type"] == "action.resolved" and e["actor_id"] == actor_id
                 and (suffix is None or e["mechanic_id"].endswith(suffix))), None)


cdef bint _has_basic_damage(object log_obj, Py_ssize_t start, object actor_id) except -1:
    cdef NativeEventLog log
    cdef _CompactEvent event
    cdef _DamageAmounts amounts
    cdef object record, mapping
    cdef Py_ssize_t i
    if type(log_obj) is NativeEventLog:
        log = <NativeEventLog>log_obj
        for i in range(start, log._records._size):
            record = log._records._at(i)
            if record is engine._OMITTED_EVENT:
                continue
            if type(record) is _CompactEvent and (<_CompactEvent>record)._mapping is None:
                event = <_CompactEvent>record
                if (event.event_type != "health.damage" or event.actor_id != actor_id
                        or not event.mechanic_id.endswith(".basic_attack")):
                    continue
                if event._core.native_damage:
                    if event._core.applied + event._core.absorbed > 0:
                        return True
                elif type(event.amount) is _DamageAmounts:
                    amounts = <_DamageAmounts>event.amount
                    if amounts.applied + amounts.absorbed > 0:
                        return True
                elif event.amount["applied"] + event.amount.get("shield_absorbed", 0) > 0:
                    return True
                continue
            mapping = (<_CompactEvent>record).mapping() if type(record) is _CompactEvent else record
            if (mapping["event_type"] == "health.damage" and mapping["actor_id"] == actor_id
                    and mapping["mechanic_id"].endswith(".basic_attack")
                    and mapping["amount"]["applied"] + mapping["amount"].get("shield_absorbed", 0) > 0):
                return True
        return False
    return any(e["event_type"] == "health.damage" and e["actor_id"] == actor_id
               and e["mechanic_id"].endswith(".basic_attack")
               and e["amount"]["applied"] + e["amount"].get("shield_absorbed", 0) > 0
               for e in log_obj[start:])


cdef object _sum_source_percent(object sources):
    cdef long long total = 0
    cdef object source, value
    if type(sources) is list and len(sources) <= 1000000:
        for source in sources:
            if type(source) is not dict or "percent" not in source:
                break
            value = source["percent"]
            if type(value) is not int or not -1000000 <= value <= 1000000:
                break
            total += value
        else:
            return total
    return sum(source["percent"] for source in sources)


cdef object _sum_source_damage(object damage):
    cdef long long total = 0
    cdef object item, value
    if type(damage) is list and len(damage) <= 1000000:
        for item in damage:
            if type(item) is not tuple or len(item) != 2:
                break
            value = item[1]
            if type(value) is not int or not -1000000 <= value <= 1000000:
                break
            total += value
        else:
            return total
    return sum(value for _, value in damage)


cdef bint _any_ricochet(object targets) except -1:
    for target in targets:
        if target.marks.get("ricochet", 0) > 0:
            return True
    return False


cdef bint _any_opposing(object battle, object affected, object side) except -1:
    for uid in affected:
        if _map_at(battle.units, uid).spec.side != side:
            return True
    return False


cdef object _echo_total_native(object battle, object ids, object opposing_side):
    """Read compact records directly. Defer unusual records to the general validator."""
    cdef object log_obj = battle._event_log
    cdef NativeEventLog log
    cdef _CompactEvent event, action
    cdef _DamageAmounts amounts
    cdef object uid, record, action_id, target
    cdef set wanted, found
    cdef Py_ssize_t index, action_index = -1, i
    cdef long long total = 0
    if type(log_obj) is not NativeEventLog:
        return NotImplemented
    log = <NativeEventLog>log_obj
    wanted = set(ids)
    if not wanted or len(wanted) != len(ids):
        return NotImplemented
    action_id = None
    for uid in ids:
        if type(uid) is not str or not uid.startswith("evt_") or not uid[4:].isdigit():
            return NotImplemented
        index = int(uid[4:]) - 1
        if index < 0 or index >= log._records._size:
            return NotImplemented
        record = log._records._at(index)
        if type(record) is not _CompactEvent:
            return NotImplemented
        event = <_CompactEvent>record
        if (event._mapping is not None or event.event_id != uid or event.event_type != "health.damage"
                or not event._core.damage_tags or not event.caused_by
                or not event._core.native_damage):
            return NotImplemented
        target = _map_get(battle.units, event.target_id)
        if target is None or target.side != opposing_side:
            return NotImplemented
        if action_id is None:
            action_id = event.caused_by[0]
        if event.caused_by != [action_id]:
            return NotImplemented
        if not 0 <= event._core.applied <= 100000000:
            return NotImplemented
        total += event._core.applied
    if type(action_id) is not str or not action_id.startswith("evt_") or not action_id[4:].isdigit():
        return NotImplemented
    action_index = int(action_id[4:]) - 1
    if action_index < 0 or action_index >= log._records._size:
        return NotImplemented
    record = log._records._at(action_index)
    if type(record) is not _CompactEvent:
        return NotImplemented
    action = <_CompactEvent>record
    if action._mapping is not None or action.event_id != action_id or action.event_type != "action.resolved":
        return NotImplemented
    found = set()
    for i in range(action_index + 1, log._records._size):
        record = log._records._at(i)
        if record is engine._OMITTED_EVENT:
            continue
        if type(record) is not _CompactEvent:
            return NotImplemented
        event = <_CompactEvent>record
        if event._mapping is not None:
            return NotImplemented
        if event.event_type != "health.damage" or event.caused_by != [action_id]:
            continue
        if not event._core.damage_tags:
            return NotImplemented
        target = _map_get(battle.units, event.target_id)
        if target is not None and target.side == opposing_side:
            found.add(event.event_id)
    return total if found == wanted else NotImplemented


cdef class NativeRandom:
    """MT19937 stream with the same integer draws and state as random.Random."""
    cdef uint32_t _mt[624]
    cdef int _pos
    cdef object _gauss_next

    def __init__(self, seed=None):
        self.seed(seed)

    cdef void _load(self, object state) except *:
        cdef int i
        words = state[1]
        for i in range(624):
            self._mt[i] = words[i]
        self._pos = words[624]
        self._gauss_next = state[2]

    def seed(self, seed=None):
        cdef int i, j, count, key_len
        cdef uint32_t key_word
        cdef object value, keys
        if type(seed) is not int:
            self._load(_random.Random(seed).getstate())
            return
        value = abs(seed)
        keys = []
        while value:
            keys.append(value & 0xffffffff)
            value >>= 32
        if not keys:
            keys.append(0)
        key_len = len(keys)
        self._mt[0] = 19650218
        for i in range(1, 624):
            self._mt[i] = 1812433253U * (self._mt[i-1] ^ (self._mt[i-1] >> 30)) + <uint32_t>i
        i = 1
        j = 0
        for count in range(max(624, key_len)):
            key_word = keys[j]
            self._mt[i] = (self._mt[i] ^ ((self._mt[i-1] ^ (self._mt[i-1] >> 30))
                                         * 1664525U)) + key_word + <uint32_t>j
            i += 1
            j += 1
            if i >= 624:
                self._mt[0] = self._mt[623]
                i = 1
            if j >= key_len:
                j = 0
        for count in range(623):
            self._mt[i] = (self._mt[i] ^ ((self._mt[i-1] ^ (self._mt[i-1] >> 30))
                                         * 1566083941U)) - <uint32_t>i
            i += 1
            if i >= 624:
                self._mt[0] = self._mt[623]
                i = 1
        self._mt[0] = 0x80000000U
        self._pos = 624
        self._gauss_next = None

    cdef inline uint32_t _word(self) noexcept:
        cdef uint32_t y
        cdef int i
        if self._pos >= 624:
            for i in range(624):
                y = (self._mt[i] & 0x80000000U) | (self._mt[(i + 1) % 624] & 0x7fffffffU)
                self._mt[i] = self._mt[(i + 397) % 624] ^ (y >> 1) ^ (0x9908b0dfU if y & 1 else 0)
            self._pos = 0
        y = self._mt[self._pos]
        self._pos += 1
        y ^= y >> 11
        y ^= (y << 7) & 0x9d2c5680U
        y ^= (y << 15) & 0xefc60000U
        return y ^ (y >> 18)

    cdef inline uint32_t _below(self, uint32_t n) noexcept:
        cdef uint32_t v, t = n
        cdef int bits = 0
        while t:
            bits += 1
            t >>= 1
        while True:
            v = self._word() >> (32 - bits)
            if v < n:
                return v

    def random(self):
        cdef uint32_t a = self._word() >> 5
        cdef uint32_t b = self._word() >> 6
        return (a * 67108864.0 + b) / 9007199254740992.0

    def getrandbits(self, k):
        cdef Py_ssize_t bits = _index(k), shift = 0
        cdef uint32_t word
        cdef object result = 0
        if bits < 0:
            raise ValueError("number of bits must be non-negative")
        while bits:
            word = self._word()
            if bits < 32:
                word >>= 32 - bits
            result |= int(word) << shift
            bits -= min(bits, 32)
            shift += 32
        return result

    def randrange(self, start, stop=None, step=1):
        start = _index(start)
        if stop is None:
            start, stop = 0, start
        else:
            stop = _index(stop)
        step = _index(step)
        if step == 0:
            raise ValueError("zero step for randrange()")
        width = stop - start
        n = (width + step - 1) // step if step > 0 else (width + step + 1) // step
        if n <= 0:
            raise ValueError("empty range for randrange()")
        if n <= 0xffffffff:
            return start + step * self._below(n)
        bits = n.bit_length()
        value = self.getrandbits(bits)
        while value >= n:
            value = self.getrandbits(bits)
        return start + step * value

    def randint(self, a, b):
        return self.randrange(a, _index(b) + 1)

    def choice(self, seq):
        n = len(seq)
        if not n:
            raise IndexError("Cannot choose from an empty sequence")
        return seq[self._below(n)] if n <= 0xffffffff else seq[self.randrange(n)]

    def getstate(self):
        return (3, tuple(self._mt[i] for i in range(624)) + (self._pos,), self._gauss_next)

    def setstate(self, state):
        reference = _random.Random()
        reference.setstate(state)
        self._load(reference.getstate())


cdef inline object _randint(object rng, int low, int high):
    if type(rng) is NativeRandom and high >= low and <long long>high - low < 0xffffffff:
        return <long long>low + (<NativeRandom>rng)._below(<uint32_t>(<long long>high - low + 1))
    return rng.randint(low, high)


cdef inline object _choice(object rng, object seq):
    cdef Py_ssize_t n
    if type(rng) is NativeRandom:
        n = len(seq)
        if 0 < n <= 0xffffffff:
            return seq[(<NativeRandom>rng)._below(<uint32_t>n)]
    return rng.choice(seq)


cdef inline object _roll_percent(object rng, object chance):
    chance = engine.round_percent(chance)
    if type(chance) is int:
        roll = _randint(rng, 1, 100)
    else:
        roll = _randint(rng, 1, 400) / 4
    return roll, roll <= chance


cdef object _omit_native(battle):
    """Reserve a compact event ID without crossing the battle method dispatcher."""
    cdef object log
    if not _standard_battle(battle):
        return battle._omit_event()
    _add_battle_sequence(battle, 1)
    ids = engine._EVENT_IDS
    event_id = ids[battle.sequence] if battle.sequence < len(ids) else f"evt_{battle.sequence:05d}"
    log = battle._event_log
    if type(log) is NativeEventLog:
        (<NativeEventLog>log)._records._append(engine._OMITTED_EVENT)
    else:
        log.append(engine._OMITTED_EVENT)
    return event_id


def _emit_native(battle, event_type, mechanic_id, actor_id, target_id, tags, **details):
    """Preserve combat events and IDs in the native compact event path."""
    if not (_standard_battle(battle) and battle.minimal_events and battle.compact_events):
        return battle._emit(event_type, mechanic_id, actor_id, target_id, tags, **details)
    if event_type not in engine._COMBAT_EVENT_TYPES:
        return _omit_native(battle)
    _add_battle_sequence(battle, 1)
    ids = engine._EVENT_IDS
    event_id = ids[battle.sequence] if battle.sequence < len(ids) else f"evt_{battle.sequence:05d}"
    log = battle._event_log
    if type(log) is NativeEventLog:
        (<NativeEventLog>log).append_record(
            event_id, event_type, mechanic_id, actor_id, target_id, tags,
            details.get("amount") or {}, details.get("caused_by") or [])
    else:
        log.append({"event_id": event_id, "event_type": event_type,
                    "mechanic_id": mechanic_id, "actor_id": actor_id,
                    "target_id": target_id, "tags": tags,
                    "amount": details.get("amount") or {},
                    "caused_by": details.get("caused_by") or []})
    return event_id



cdef inline bint _dispatch_enabled(object battle):
    return _standard_battle(battle) and battle._fast_state


cdef object _dispatch_attack(object battle, object actor, object target_ids,
                             object damage_type, object multiplier_quarters,
                             object mechanic_id=None, object distribution=None,
                             object target_shape=None, object caused_by=None, bint trigger_follow_up=True,
                             object echo_percent=None, object echo_source_id=None,
                             object damage_increase_percent=0,
                             object amplification_sources=None):
    cdef FastUnitState unit
    cdef object action
    if _dispatch_enabled(battle) and isinstance(actor, FastUnitState):
        unit = <FastUnitState>actor
        action = _rune_attack_native(battle, unit, target_ids, damage_type,
                                     multiplier_quarters, mechanic_id, distribution,
                                     target_shape, trigger_follow_up, echo_percent,
                                     echo_source_id, damage_increase_percent,
                                     amplification_sources, caused_by)
        if type(battle) is enemy_module.Phase1Battle:
            return _enemy_attack_reactions(battle, unit, target_ids, action)
        return action
    return battle._attack(actor, target_ids, damage_type, multiplier_quarters,
                          mechanic_id=mechanic_id, distribution=distribution,
                          target_shape=target_shape, trigger_follow_up=trigger_follow_up,
                          echo_percent=echo_percent, echo_source_id=echo_source_id,
                          damage_increase_percent=damage_increase_percent,
                          amplification_sources=amplification_sources, caused_by=caused_by)


def _dispatch_basic(battle, actor, target_id, caused_by=None):
    if _dispatch_enabled(battle) and isinstance(actor, FastUnitState):
        if type(battle) is enemy_module.Phase1Battle:
            return enemy_basic_fast(battle, actor, target_id, caused_by=caused_by)
        return rune_basic_fast(battle, actor, target_id, caused_by=caused_by)
    return battle._basic(actor, target_id, caused_by=caused_by)


def _dispatch_change_energy(battle, unit, delta, mechanic_id, actor_id=None, caused_by=None):
    if _dispatch_enabled(battle) and isinstance(unit, FastUnitState):
        if type(battle) is enemy_module.Phase1Battle:
            return enemy_change_energy_fast(battle, unit, delta, mechanic_id, actor_id, caused_by)
        return change_energy_fast(battle, unit, delta, mechanic_id, actor_id, caused_by)
    return battle._change_energy(unit, delta, mechanic_id, actor_id, caused_by=caused_by)


cdef object _dispatch_change_sp(battle, delta, mechanic_id, actor_id):
    if _dispatch_enabled(battle):
        result = change_sp_fast(battle, delta, mechanic_id, actor_id)
        if result is not NotImplemented:
            return result
    return battle._change_sp(delta, mechanic_id, actor_id)


cdef object _dispatch_living_ids(battle, side):
    if _dispatch_enabled(battle):
        result = living_ids_fast(battle.units, battle.formation[side])
        if result is not NotImplemented:
            return result
    return battle._living_ids(side)


cdef object _dispatch_start_turn(battle, unit_id):
    if _dispatch_enabled(battle) and isinstance(_map_get(battle.units, unit_id), FastUnitState):
        return rune_start_turn_fast(battle, unit_id)
    return battle.start_turn(unit_id)


cdef object _dispatch_end_turn(battle):
    if _dispatch_enabled(battle) and isinstance(_map_get(battle.units, battle.active_actor_id), FastUnitState):
        return rune_end_turn_fast(battle)
    return battle.end_turn()


def _dispatch_act(battle, actor_id, action, target_id=None):
    if _dispatch_enabled(battle) and isinstance(_map_get(battle.units, actor_id), FastUnitState):
        return rune_act_fast(battle, actor_id, action, target_id)
    return battle.act(actor_id, action, target_id)


cdef object _dispatch_ultimate(battle, actor, target_id):
    if _dispatch_enabled(battle) and isinstance(actor, FastUnitState):
        return rune_ultimate_fast(battle, actor, target_id)
    return battle._ultimate(actor, target_id)


cdef object _dispatch_extra__rune_strength(battle, actor, name):
    if _dispatch_enabled(battle) and isinstance(actor, FastUnitState):
        result = rune_rune_strength_fast(battle, actor, name)
        if result is not NotImplemented:
            return result
    return battle._rune_strength(actor, name)


cdef object _dispatch_extra__rune_value(battle, actor, name, field):
    if _dispatch_enabled(battle) and isinstance(actor, FastUnitState):
        result = rune_rune_value_fast(battle, actor, name, field)
        if result is not NotImplemented:
            return result
    return battle._rune_value(actor, name, field)


cdef object _dispatch_extra__rune_ready(battle, actor, name):
    if _dispatch_enabled(battle) and isinstance(actor, FastUnitState):
        result = rune_ready_fast(battle, actor, name)
        if result is not NotImplemented:
            return result
    return battle._rune_ready(actor, name)


def _dispatch_extra__rune_cooldown(battle, actor, name, caused_by=None):
    if _dispatch_enabled(battle) and isinstance(actor, FastUnitState):
        result = rune_rune_cooldown_fast(battle, actor, name, caused_by)
        if result is not NotImplemented:
            return result
    return battle._rune_cooldown(actor, name, caused_by)


cdef object _dispatch_extra__rune_recycle(battle, actor):
    if _dispatch_enabled(battle) and isinstance(actor, FastUnitState):
        result = rune_rune_recycle_fast(battle, actor)
        if result is not NotImplemented:
            return result
    return battle._rune_recycle(actor)


cdef object _dispatch_extra__rune_progress(battle, actor, target, name, percent, sign):
    if _dispatch_enabled(battle) and isinstance(actor, FastUnitState) and isinstance(target, FastUnitState):
        result = rune_progress_fast(battle, actor, target, name, percent, sign)
        if result is not NotImplemented:
            return result
    return battle._rune_progress(actor, target, name, percent, sign)


cdef object _dispatch_extra__on_attack_received(battle, attacker, defender, damage_event_id, hp_lost, shield_absorbed):
    if _dispatch_enabled(battle) and isinstance(attacker, FastUnitState):
        result = rune_on_attack_received_fast(battle, attacker, defender, damage_event_id, hp_lost, shield_absorbed)
        if result is not NotImplemented:
            return result
    return battle._on_attack_received(attacker, defender, damage_event_id, hp_lost, shield_absorbed)


cdef object _dispatch_extra__siphon(battle, actor, hp_lost, cause):
    if _dispatch_enabled(battle) and isinstance(actor, FastUnitState):
        result = siphon_fast(battle, actor, hp_lost, cause)
        if result is not NotImplemented:
            return result
    return battle._siphon(actor, hp_lost, cause)


cdef object _dispatch_extra__fixed_hp_damage(battle, target, amount, source_id, mechanic_id, caused_by=None, amount_extra=None, distributed=False, reaction=False):
    if _dispatch_enabled(battle) and isinstance(target, FastUnitState):
        result = fixed_hp_damage_fast(battle, target, amount, source_id, mechanic_id, caused_by=caused_by, amount_extra=amount_extra, distributed=distributed, reaction=reaction)
        if result is not NotImplemented:
            return result
    return battle._fixed_hp_damage(target, amount, source_id, mechanic_id, caused_by=caused_by, amount_extra=amount_extra, distributed=distributed, reaction=reaction)


def _dispatch_extra_heal_flat(battle, target_id, amount, source_id, mechanic_id, caused_by=None):
    if _dispatch_enabled(battle) and isinstance(_map_get(battle.units, target_id), FastUnitState):
        result = heal_flat_fast(battle, target_id, amount, source_id, mechanic_id, caused_by=caused_by)
        if result is not NotImplemented:
            return result
    return battle.heal_flat(target_id, amount, source_id, mechanic_id, caused_by=caused_by)


cdef object _dispatch_extra__consume_basic_buff(battle, actor):
    if _dispatch_enabled(battle) and isinstance(actor, FastUnitState):
        result = consume_basic_buff_fast(battle, actor)
        if result is not NotImplemented:
            return result
    return battle._consume_basic_buff(actor)


cdef object _dispatch_extra__selected_targets(battle, actor, side, target_id):
    if _dispatch_enabled(battle) and isinstance(actor, FastUnitState):
        result = selected_targets_fast(battle, actor, side, target_id)
        if result is not NotImplemented:
            return result
    return battle._selected_targets(actor, side, target_id)


def _dispatch_extra__tsunade_roll(battle, actor, mechanic, chance, target_id=None):
    if _dispatch_enabled(battle) and isinstance(actor, FastUnitState):
        result = tsunade_roll_fast(battle, actor, mechanic, chance, target_id)
        if result is not NotImplemented:
            return result
    return battle._tsunade_roll(actor, mechanic, chance, target_id)


cdef object _dispatch_extra__proc_chance(battle, actor, chance):
    if _dispatch_enabled(battle) and isinstance(actor, FastUnitState):
        result = proc_chance_fast(battle, actor, chance)
        if result is not NotImplemented:
            return result
    return battle._proc_chance(actor, chance)


cdef object _dispatch_extra__critical_multiplier(battle, source_id):
    if _dispatch_enabled(battle) and isinstance(_map_get(battle.units, source_id), FastUnitState):
        result = critical_multiplier_fast(battle, source_id)
        if result is not NotImplemented:
            return result
    return battle._critical_multiplier(source_id)


cdef object _dispatch_extra__critical_damage(battle, source_id, amount):
    if _dispatch_enabled(battle) and isinstance(_map_get(battle.units, source_id), FastUnitState):
        result = critical_damage_fast(battle, source_id, amount)
        if result is not NotImplemented:
            return result
    return battle._critical_damage(source_id, amount)


cdef object _dispatch_extra__can_blood_shield(battle, actor):
    if _dispatch_enabled(battle) and isinstance(actor, FastUnitState):
        result = can_blood_shield_fast(battle, actor)
        if result is not NotImplemented:
            return result
    return battle._can_blood_shield(actor)


cdef object _dispatch_extra__remove_source_taunts(battle, source):
    if _dispatch_enabled(battle) and isinstance(source, FastUnitState):
        result = remove_source_taunts_fast(battle, source)
        if result is not NotImplemented:
            return result
    return battle._remove_source_taunts(source)


cdef object _dispatch_extra__shadow_cast_bonus(battle, actor):
    if _dispatch_enabled(battle) and isinstance(actor, FastUnitState):
        result = shadow_cast_bonus_fast(battle, actor)
        if result is not NotImplemented:
            return result
    return battle._shadow_cast_bonus(actor)


def _dispatch_extra_grant_shield(battle, target_id, amount, source_id, caused_by=None, mechanic_id='logan.blood_shield'):
    if _dispatch_enabled(battle) and isinstance(_map_get(battle.units, target_id), FastUnitState):
        result = grant_shield_fast(battle, target_id, amount, source_id, caused_by=caused_by, mechanic_id=mechanic_id)
        if result is not NotImplemented:
            return result
    return battle.grant_shield(target_id, amount, source_id, caused_by=caused_by, mechanic_id=mechanic_id)


def _dispatch_extra_apply_vulnerability(battle, target_id, percent, turns, source_id, caused_by=None, mechanic_id='status.vulnerability'):
    if _dispatch_enabled(battle) and isinstance(_map_get(battle.units, target_id), FastUnitState):
        result = apply_vulnerability_fast(battle, target_id, percent, turns, source_id, caused_by=caused_by, mechanic_id=mechanic_id)
        if result is not NotImplemented:
            return result
    return battle.apply_vulnerability(target_id, percent, turns, source_id, caused_by=caused_by, mechanic_id=mechanic_id)


def _dispatch_extra_apply_shred(battle, target_id, percent, turns, source_id, kind='both', mechanic_id='status.shred', caused_by=None, stack_group=None):
    if _dispatch_enabled(battle) and isinstance(_map_get(battle.units, target_id), FastUnitState):
        result = apply_shred_fast(battle, target_id, percent, turns, source_id, kind=kind, mechanic_id=mechanic_id, caused_by=caused_by, stack_group=stack_group)
        if result is not NotImplemented:
            return result
    return battle.apply_shred(target_id, percent, turns, source_id, kind=kind, mechanic_id=mechanic_id, caused_by=caused_by, stack_group=stack_group)


def _dispatch_extra_resolve_taunt(battle, actor_id, normal_target, shape='single'):
    if _dispatch_enabled(battle) and isinstance(_map_get(battle.units, actor_id), FastUnitState):
        result = resolve_taunt_fast(battle, actor_id, normal_target, shape)
        if result is not NotImplemented:
            return result
    return battle.resolve_taunt(actor_id, normal_target, shape)



def _dispatch_extra_apply_basic_amplification(battle, target_id, percent, source_id, *, mechanic_id='effect.amplification', caused_by=None):
    if _dispatch_enabled(battle) and isinstance(_map_get(battle.units, target_id), FastUnitState):
        result = apply_basic_amplification_fast(battle, target_id, percent, source_id, mechanic_id=mechanic_id, caused_by=caused_by)
        if result is not NotImplemented:
            return result
    return battle.apply_basic_amplification(target_id, percent, source_id, mechanic_id=mechanic_id, caused_by=caused_by)


def _dispatch_extra__momentum(battle, unit, count, cause, reason, *, percent=20):
    if _dispatch_enabled(battle) and isinstance(unit, FastUnitState):
        result = momentum_fast(battle, unit, count, cause, reason, percent=percent)
        if result is not NotImplemented:
            return result
    return battle._momentum(unit, count, cause, reason, percent=percent)


cdef object _dispatch_extra__launch_meteor_shower_attack(battle, actor, caused_by):
    if _dispatch_enabled(battle) and isinstance(actor, FastUnitState):
        result = launch_meteor_shower_attack_fast(battle, actor, caused_by)
        if result is not NotImplemented:
            return result
    return battle._launch_meteor_shower_attack(actor, caused_by)


cdef object _dispatch_extra__aurora_advance(battle, actor, cause, reason):
    if _dispatch_enabled(battle) and isinstance(actor, FastUnitState):
        result = aurora_advance_fast(battle, actor, cause, reason)
        if result is not NotImplemented:
            return result
    return battle._aurora_advance(actor, cause, reason)


cdef object _dispatch_extra__absorb_shields(battle, target, damage, caused_by):
    if _dispatch_enabled(battle) and isinstance(target, FastUnitState):
        result = absorb_shields_fast(battle, target, damage, caused_by)
        if result is not NotImplemented:
            return result
    return battle._absorb_shields(target, damage, caused_by)


cdef object _dispatch_extra__tsunade_boost(battle, actor, cause):
    if _dispatch_enabled(battle) and isinstance(actor, FastUnitState):
        result = tsunade_boost_fast(battle, actor, cause)
        if result is not NotImplemented:
            return result
    return battle._tsunade_boost(actor, cause)


cdef object _dispatch_extra__trigger_soul_follow_up(battle, target_ids, caused_by):
    if _dispatch_enabled(battle):
        result = soul_follow_up_fast(battle, target_ids, caused_by)
        if result is not NotImplemented:
            return result
    return battle._trigger_soul_follow_up(target_ids, caused_by)


cdef object _dispatch_extra__trigger_shade_desolated_prison(battle, actor, cause):
    if _dispatch_enabled(battle) and isinstance(actor, FastUnitState):
        result = trigger_shade_desolated_prison_fast(battle, actor, cause)
        if result is not NotImplemented:
            return result
    return battle._trigger_shade_desolated_prison(actor, cause)


cdef object _dispatch_extra__trigger_prismatic_field(battle, attacker, cause):
    if _dispatch_enabled(battle) and isinstance(attacker, FastUnitState):
        result = trigger_prismatic_field_fast(battle, attacker, cause)
        if result is not NotImplemented:
            return result
    return battle._trigger_prismatic_field(attacker, cause)


cdef object _dispatch_extra__transfer_radiant_glow(battle, target):
    if _dispatch_enabled(battle) and isinstance(target, FastUnitState):
        result = transfer_radiant_glow_fast(battle, target)
        if result is not NotImplemented:
            return result
    return battle._transfer_radiant_glow(target)


cdef object _dispatch_extra__tidal_wave(battle, actor, target_id):
    if _dispatch_enabled(battle) and isinstance(actor, FastUnitState):
        result = rune_tidal_wave_fast(battle, actor, target_id)
        if result is not NotImplemented:
            return result
    return battle._tidal_wave(actor, target_id)


cdef object _dispatch_extra__sponsor(battle, actor, target_id):
    if _dispatch_enabled(battle) and isinstance(actor, FastUnitState):
        result = rune_sponsor_fast(battle, actor, target_id)
        if result is not NotImplemented:
            return result
    return battle._sponsor(actor, target_id)


cdef object _dispatch_extra__soul_basic_targets(battle, primary):
    if _dispatch_enabled(battle):
        result = soul_basic_targets_fast(battle, primary)
        if result is not NotImplemented:
            return result
    return battle._soul_basic_targets(primary)


cdef object _dispatch_extra__shade_eclipse(battle, actor):
    if _dispatch_enabled(battle) and isinstance(actor, FastUnitState):
        result = shade_eclipse_fast(battle, actor)
        if result is not NotImplemented:
            return result
    return battle._shade_eclipse(actor)


def _dispatch_extra__shade_basic(battle, actor, caused_by=None):
    if _dispatch_enabled(battle) and isinstance(actor, FastUnitState):
        result = shade_basic_fast(battle, actor, caused_by)
        if result is not NotImplemented:
            return result
    return battle._shade_basic(actor, caused_by)


cdef object _dispatch_extra__set_max_hp(battle, target, new_max, source_id, percent):
    if _dispatch_enabled(battle) and isinstance(target, FastUnitState):
        result = set_max_hp_fast(battle, target, new_max, source_id, percent)
        if result is not NotImplemented:
            return result
    return battle._set_max_hp(target, new_max, source_id, percent)


cdef object _dispatch_extra__resolve_ricochet(battle, actor, source_damage, damage_type, caused_by, damage_events):
    if _dispatch_enabled(battle) and isinstance(actor, FastUnitState):
        result = resolve_ricochet_fast(battle, actor, source_damage, damage_type, caused_by, damage_events)
        if result is not NotImplemented:
            return result
    return battle._resolve_ricochet(actor, source_damage, damage_type, caused_by, damage_events)


cdef object _dispatch_extra__resolve_reflect(battle, attacker, defender, damage_event_id, absorbed):
    if _dispatch_enabled(battle) and isinstance(attacker, FastUnitState) and isinstance(defender, FastUnitState):
        result = resolve_reflect_fast(battle, attacker, defender, damage_event_id, absorbed)
        if result is not NotImplemented:
            return result
    return battle._resolve_reflect(attacker, defender, damage_event_id, absorbed)


cdef object _dispatch_extra__resolve_owned_ricochet(battle, actor, source_damage, damage_type, caused_by, damage_events):
    if _dispatch_enabled(battle) and isinstance(actor, FastUnitState):
        result = resolve_owned_ricochet_fast(battle, actor, source_damage, damage_type, caused_by, damage_events)
        if result is not NotImplemented:
            return result
    return battle._resolve_owned_ricochet(actor, source_damage, damage_type, caused_by, damage_events)


cdef object _dispatch_extra__radiant_glow(battle, actor):
    if _dispatch_enabled(battle) and isinstance(actor, FastUnitState):
        result = rune_radiant_glow_fast(battle, actor)
        if result is not NotImplemented:
            return result
    return battle._radiant_glow(actor)


cdef object _dispatch_extra__prismatic_field(battle, actor):
    if _dispatch_enabled(battle) and isinstance(actor, FastUnitState):
        result = prismatic_field_fast(battle, actor)
        if result is not NotImplemented:
            return result
    return battle._prismatic_field(actor)


cdef object _dispatch_extra__monsoon_spring(battle, actor):
    if _dispatch_enabled(battle) and isinstance(actor, FastUnitState):
        result = monsoon_spring_fast(battle, actor)
        if result is not NotImplemented:
            return result
    return battle._monsoon_spring(actor)


cdef object _dispatch_extra__lily_amplify(battle, actor, cause):
    if _dispatch_enabled(battle) and isinstance(actor, FastUnitState):
        result = lily_amplify_fast(battle, actor, cause)
        if result is not NotImplemented:
            return result
    return battle._lily_amplify(actor, cause)


cdef object _dispatch_extra__enhance(battle, actor):
    if _dispatch_enabled(battle) and isinstance(actor, FastUnitState):
        result = rune_enhance_fast(battle, actor)
        if result is not NotImplemented:
            return result
    return battle._enhance(actor)


cdef object _dispatch_extra__empower_blood_pact(battle, actor):
    if _dispatch_enabled(battle) and isinstance(actor, FastUnitState):
        result = empower_blood_pact_fast(battle, actor)
        if result is not NotImplemented:
            return result
    return battle._empower_blood_pact(actor)


cdef object _dispatch_extra__dylan_critical_boost(battle, actor):
    if _dispatch_enabled(battle) and isinstance(actor, FastUnitState):
        result = dylan_critical_boost_fast(battle, actor)
        if result is not NotImplemented:
            return result
    return battle._dylan_critical_boost(actor)


cdef object _dispatch_extra__critical_chance(battle, actor):
    if _dispatch_enabled(battle) and isinstance(actor, FastUnitState):
        result = critical_chance_fast(battle, actor)
        if result is not NotImplemented:
            return result
    return battle._critical_chance(actor)


cdef object _dispatch_extra__apply_ricochet_mark(battle, actor, target, caused_by):
    if _dispatch_enabled(battle) and isinstance(actor, FastUnitState) and isinstance(target, FastUnitState):
        result = apply_ricochet_mark_fast(battle, actor, target, caused_by)
        if result is not NotImplemented:
            return result
    return battle._apply_ricochet_mark(actor, target, caused_by)


def _dispatch_extra_apply_taunt(battle, target_id, percent, turns, source_id, *, refresh=False, caused_by=None):
    if _dispatch_enabled(battle) and isinstance(_map_get(battle.units, target_id), FastUnitState):
        result = apply_taunt_fast(battle, target_id, percent, turns, source_id, refresh=refresh, caused_by=caused_by)
        if result is not NotImplemented:
            return result
    return battle.apply_taunt(target_id, percent, turns, source_id, refresh=refresh, caused_by=caused_by)


def _dispatch_extra_apply_stun(battle, target_id, turns, source_id, *, caused_by=None):
    if _dispatch_enabled(battle) and isinstance(_map_get(battle.units, target_id), FastUnitState):
        result = apply_stun_fast(battle, target_id, turns, source_id, caused_by=caused_by)
        if result is not NotImplemented:
            return result
    return battle.apply_stun(target_id, turns, source_id, caused_by=caused_by)


def _dispatch_extra_apply_slow(battle, target_id, percent, turns, source_id, mechanic_id, *, caused_by=None):
    if _dispatch_enabled(battle) and isinstance(_map_get(battle.units, target_id), FastUnitState):
        result = apply_slow_fast(battle, target_id, percent, turns, source_id, mechanic_id, caused_by=caused_by)
        if result is not NotImplemented:
            return result
    return battle.apply_slow(target_id, percent, turns, source_id, mechanic_id, caused_by=caused_by)


def _dispatch_extra_apply_recoil(battle, target_id, percent, source_id, *, caused_by=None):
    if _dispatch_enabled(battle) and isinstance(_map_get(battle.units, target_id), FastUnitState):
        result = apply_recoil_fast(battle, target_id, percent, source_id, caused_by=caused_by)
        if result is not NotImplemented:
            return result
    return battle.apply_recoil(target_id, percent, source_id, caused_by=caused_by)


cdef object _dispatch_extra_apply_echo(battle, source_id, damage_event_ids, percent):
    if _dispatch_enabled(battle):
        result = apply_echo_fast(battle, source_id, damage_event_ids, percent)
        if result is not NotImplemented:
            return result
    return battle.apply_echo(source_id, damage_event_ids, percent)


def _dispatch_extra_apply_bleed(battle, target_id, source_id, *, maximum_stacks=10):
    if _dispatch_enabled(battle) and isinstance(_map_get(battle.units, target_id), FastUnitState):
        result = apply_bleed_fast(battle, target_id, source_id, maximum_stacks=maximum_stacks)
        if result is not NotImplemented:
            return result
    return battle.apply_bleed(target_id, source_id, maximum_stacks=maximum_stacks)


def _dispatch_extra_apply_attack_boost(battle, target_id, percent, source_id, *, maximum_stacks=5):
    if _dispatch_enabled(battle) and isinstance(_map_get(battle.units, target_id), FastUnitState):
        result = apply_attack_boost_fast(battle, target_id, percent, source_id, maximum_stacks=maximum_stacks)
        if result is not NotImplemented:
            return result
    return battle.apply_attack_boost(target_id, percent, source_id, maximum_stacks=maximum_stacks)


cdef object _dispatch_extra__first_strike(battle, actor, target_id):
    if _dispatch_enabled(battle) and isinstance(actor, FastUnitState):
        result = rune_first_strike_fast(battle, actor, target_id)
        if result is not NotImplemented:
            return result
    return battle._first_strike(actor, target_id)


cdef object _dispatch_extra__luna_exposed(battle, actor):
    if _dispatch_enabled(battle) and isinstance(actor, FastUnitState):
        result = rune_luna_exposed_fast(battle, actor)
        if result is not NotImplemented:
            return result
    return battle._luna_exposed(actor)


cdef object _dispatch_extra__arcane_acid(battle, actor):
    if _dispatch_enabled(battle) and isinstance(actor, FastUnitState):
        result = rune_arcane_acid_fast(battle, actor)
        if result is not NotImplemented:
            return result
    return battle._arcane_acid(actor)


cdef object _dispatch_extra__body_slam(battle, actor, target_id):
    if _dispatch_enabled(battle) and isinstance(actor, FastUnitState):
        result = rune_body_slam_fast(battle, actor, target_id)
        if result is not NotImplemented:
            return result
    return battle._body_slam(actor, target_id)


cdef object _dispatch_extra__blood_shield(battle, actor):
    if _dispatch_enabled(battle) and isinstance(actor, FastUnitState):
        result = rune_blood_shield_fast(battle, actor)
        if result is not NotImplemented:
            return result
    return battle._blood_shield(actor)




cdef object _dispatch_extra_ready_turns(object battle):
    if _dispatch_enabled(battle):
        result = ready_turns_fast(battle)
        if result is not NotImplemented:
            return result
    return battle.ready_turns()


cdef object _dispatch_extra__opposing_side(object battle, object actor):
    if _dispatch_enabled(battle) and isinstance(actor, FastUnitState):
        return "enemy" if (<FastUnitState>actor).spec.side == "ally" else "ally"
    return battle._opposing_side(actor)


cdef object _native_target_alive(object battle, object side, object target_id):
    cdef object formation = battle.formation[side]
    cdef object units = battle.units
    cdef NativeEffectVector order
    cdef NativeEffectMap roster
    cdef FastUnitState unit
    cdef object uid, value
    cdef Py_ssize_t i, slot
    cdef bint alive = False
    if (type(formation) is not NativeEffectVector or type(units) is not NativeEffectMap
            or type(target_id) is not str):
        return NotImplemented
    order = <NativeEffectVector>formation
    roster = <NativeEffectMap>units
    for i in range(order._size):
        uid = order._at(i)
        slot = roster._find(uid)
        if slot < 0:
            return NotImplemented
        value = roster._values._at(slot)
        if type(value) is not FastUnitState:
            return NotImplemented
        if uid == target_id:
            unit = <FastUnitState>value
            alive = not unit.downed and not unit.removed
    return bool(alive)


cdef object _native_blast_targets(object battle, object primary, object side, object error):
    cdef object formation = battle.formation[side]
    cdef object units = battle.units
    cdef NativeEffectVector order
    cdef NativeEffectMap roster
    cdef FastUnitState unit
    cdef object uid, value
    cdef Py_ssize_t i, index = -1, slot
    cdef list result
    if (type(formation) is NativeEffectVector and type(units) is NativeEffectMap
            and type(primary) is str):
        order = <NativeEffectVector>formation
        roster = <NativeEffectMap>units
        for i in range(order._size):
            uid = order._at(i)
            slot = roster._find(uid)
            if slot < 0:
                break
            value = roster._values._at(slot)
            if type(value) is not FastUnitState:
                break
            if index < 0 and uid == primary:
                unit = <FastUnitState>value
                if not unit.downed and not unit.removed:
                    index = i
        else:
            if index < 0:
                raise ValueError(error)
            result = []
            for i in range(max(0, index - 1), min(order._size, index + 2)):
                uid = order._at(i)
                slot = roster._find(uid)
                unit = <FastUnitState>roster._values._at(slot)
                if not unit.downed and not unit.removed:
                    result.append(uid)
            return result
    # Preserve the general collection behavior for custom rosters.
    cdef list living = _dispatch_living_ids(battle, side)
    if primary not in living:
        raise ValueError(error)
    index = formation.index(primary)
    return [uid for uid in formation[max(0, index - 1):index + 2] if uid in living]


cdef object _dispatch_extra__blast_targets(object battle, object primary):
    if _dispatch_enabled(battle):
        return _native_blast_targets(battle, primary, "enemy",
                                     "Blast attack requires a living primary enemy target")
    return battle._blast_targets(primary)


cdef object _dispatch_extra__enemy_blast_targets(object battle, object primary):
    if _dispatch_enabled(battle):
        return _native_blast_targets(battle, primary, "ally",
                                     "Enemy Blast requires a living ally target")
    return battle._enemy_blast_targets(primary)


def _dispatch_extra__passive_roll(battle, actor, target, mechanic_id, caused_by, *, chance):
    if (_dispatch_enabled(battle) and type(battle) is enemy_module.Phase1Battle
            and isinstance(actor, FastUnitState) and isinstance(target, FastUnitState)):
        return enemy_passive_roll_fast(battle, actor, target, mechanic_id, caused_by, chance=chance)
    return battle._passive_roll(actor, target, mechanic_id, caused_by, chance=chance)


cdef object _dispatch_extra__fraction_text(object battle, object value):
    if _dispatch_enabled(battle):
        return f"{value.numerator}/{value.denominator}"
    return battle._fraction_text(value)


cdef object _dispatch_extra__expire_dark_matter_immunity(object battle, object unit_id):
    if _dispatch_enabled(battle):
        applied = battle.dark_matter_immunity.get(unit_id)
        if applied is not None and battle.rune_turns[unit_id] >= applied + rune_module.RUNE_TUNING["dark_matter"]["immunity_turns"]:
            del battle.dark_matter_immunity[unit_id]
            _emit_native(battle, "status.expired", "rune.dark_matter.immunity", unit_id, unit_id,
                         ["domain.status", "trigger.turn_end"], amount={"reason": "duration_elapsed"})
        return None
    return battle._expire_dark_matter_immunity(unit_id)


cdef object _dispatch_extra__tick_marks(object battle, object target):
    if _dispatch_enabled(battle) and tick_statuses_fast(battle, target):
        return None
    return battle._tick_marks(target)


cdef object _dispatch_extra__end_slow(object battle, object unit):
    if _dispatch_enabled(battle) and end_slow_fast(battle, unit):
        return None
    return battle._end_slow(unit)


cdef object _dispatch_extra__end_blood_effects(object battle, object unit):
    if _dispatch_enabled(battle) and end_blood_effects_fast(battle, unit):
        return None
    return battle._end_blood_effects(unit)


cdef object _dispatch_extra__apply_defense(object battle, object attacker, object target,
                                           object raw_damage, object damage_type):
    if (_dispatch_enabled(battle) and isinstance(attacker, FastUnitState)
            and isinstance(target, FastUnitState)):
        attack = (<FastUnitState>attacker).damage_attack
        if damage_type == "true" or attack == 0:
            return raw_damage, Fraction(1)
        physical, magical = (<FastUnitState>target).effective_defenses
        physical_pen, magical_pen = attacker.spec.penetration()
        if physical_pen or magical_pen:
            physical, magical = engine.penetrated_defenses(
                target.spec.stats.physical_defense, target.spec.stats.magical_defense,
                physical, magical, physical_pen, magical_pen)
        factor = engine.defense_factor_for(attack, physical, magical, damage_type,
                                           attacker.spec.defense_ignore_percent)
        return engine.round_ratio(raw_damage * factor.numerator, factor.denominator), factor
    return battle._apply_defense(attacker, target, raw_damage, damage_type)


cdef object _dispatch_extra_enemy_special(object battle, object actor, object target_id):
    if (_dispatch_enabled(battle) and type(battle) is enemy_module.Phase1Battle
            and isinstance(actor, FastUnitState)):
        return enemy_enemy_special_fast(battle, actor, target_id)
    return battle.enemy_special(actor, target_id)


cdef object _dispatch_extra_enemy_ultimate(object battle, object actor):
    if (_dispatch_enabled(battle) and type(battle) is enemy_module.Phase1Battle
            and isinstance(actor, FastUnitState)):
        return enemy_enemy_ultimate_fast(battle, actor)
    return battle.enemy_ultimate(actor)



cdef object _dispatch_extra__tick_radiant_glow(object battle, object target):
    if _dispatch_enabled(battle) and tick_radiant_glow_fast(battle, target):
        return None
    return battle._tick_radiant_glow(target)


cdef object _dispatch_extra__tick_bleed(object battle, object target):
    if _dispatch_enabled(battle) and tick_bleed_fast(battle, target):
        return None
    return battle._tick_bleed(target)


def _dispatch_extra__resolve_lethality(battle, actor, target, was_marked, caused_by, *, critical=False):
    if (_dispatch_enabled(battle)
            and resolve_lethality_fast(battle, actor, target, was_marked, caused_by, critical)):
        return None
    return battle._resolve_lethality(actor, target, was_marked, caused_by, critical=critical)


cdef object _dispatch_extra__apply_passive_stun(object battle, object actor, object target,
                                               object caused_by):
    if (_dispatch_enabled(battle) and type(battle) is enemy_module.Phase1Battle
            and isinstance(actor, FastUnitState) and isinstance(target, FastUnitState)):
        return enemy_apply_passive_stun_fast(battle, actor, target, caused_by)
    return battle._apply_passive_stun(actor, target, caused_by)


# Bound stored ratios so intermediate cross-products fit signed 64-bit C integers.
cdef long long _RATIO_LIMIT = 1048576


cdef inline long long _ratio_gcd(long long a, long long b) noexcept:
    cdef long long r
    if a < 0:
        a = -a
    while b:
        r = a % b
        a = b
        b = r
    return a


cdef inline void _reduce_ratio(long long* n, long long* d) noexcept:
    cdef long long common = _ratio_gcd(n[0], d[0])
    n[0] //= common
    d[0] //= common


cdef void _shift_progress_ratio(FastUnitState unit, object numerator, int denominator) except *:
    """Shift bounded turn progress in C, retaining arbitrary-precision fallback."""
    cdef long long n, d, delta
    if (unit._core.progress_native and type(numerator) is int
            and -1048576 <= numerator <= 1048576 and 0 < denominator <= 1048576):
        delta = numerator
        n = unit._core.progress_n * denominator + delta * unit._core.progress_d
        d = unit._core.progress_d * denominator
        _reduce_ratio(&n, &d)
        if -_RATIO_LIMIT <= n <= _RATIO_LIMIT and d <= _RATIO_LIMIT:
            unit._set_progress_ratio(n, d)
            return
    unit.action_progress += Fraction(numerator, denominator)


@lru_cache(maxsize=32768)
def advance_timeline_fast(cycle_value, tuple state):
    """Advance exact turn progress with bounded C integer arithmetic.

    Unusual values retain the reference timeline's arbitrary precision.
    """
    cdef long long n, d, speed, candidate_n, candidate_d
    cdef long long best_n = 0, best_d = 1, out_n, out_d, cycle
    cdef bint first = True
    cdef object speed_value, progress
    cdef list updated
    if (type(cycle_value) is not int or not 0 < cycle_value <= 1000000 or not state):
        return engine._advance_timeline(cycle_value, state)
    cycle = cycle_value
    for speed_value, progress in state:
        if (type(speed_value) is not int or not 0 < speed_value <= 1000
                or type(progress) is not Fraction
                or abs(progress.numerator) > _RATIO_LIMIT
                or progress.denominator > _RATIO_LIMIT):
            return engine._advance_timeline(cycle_value, state)
        speed = speed_value
        n = progress.numerator
        d = progress.denominator
        candidate_n = d - n
        candidate_d = d * speed
        if first or candidate_n * best_d < best_n * candidate_d:
            best_n = candidate_n
            best_d = candidate_d
            first = False
    if best_n <= 0:
        return Fraction(0), tuple(progress for _, progress in state)
    _reduce_ratio(&best_n, &best_d)
    elapsed = Fraction(best_n * cycle, best_d)
    updated = []
    for speed_value, progress in state:
        speed = speed_value
        n = progress.numerator
        d = progress.denominator
        out_n = n * best_d + speed * best_n * d
        out_d = d * best_d
        updated.append(Fraction(out_n, out_d))
    return elapsed, tuple(updated)


cpdef object change_sp_fast(battle, delta, mechanic_id, actor_id):
    """Clamp common Skill Point changes with bounded C integers."""
    cdef long long before, change, maximum, after
    if (type(delta) is not int or type(battle.skill_points) is not int
            or type(battle.max_skill_points) is not int
            or abs(delta) > 1152921504606846976
            or abs(battle.skill_points) > 1152921504606846976
            or abs(battle.max_skill_points) > 1152921504606846976):
        return NotImplemented
    before = battle.skill_points
    change = delta
    maximum = battle.max_skill_points
    after = before + change
    if after < 0:
        after = 0
    if after > maximum:
        after = maximum
    battle.skill_points = after
    if battle.minimal_events and battle.compact_events:
        _omit_native(battle)
        return None
    _emit_native(battle, "resource.changed", mechanic_id, actor_id, None,
                 ["domain.resource"],
                 amount={"resource": "skill_points", "requested_delta": delta,
                         "applied_delta": after - before},
                 state_change={"field": "skill_points", "before": before, "after": after})
    return None


def soul_follow_up_fast(battle, target_ids, caused_by):
    """Resolve Soul's follow-up with typed charge state."""
    cdef FastUnitState soul
    cdef object value, before
    cdef list targets
    for value in battle.units.values():
        if value.spec.character == "soul" and value.alive:
            if not isinstance(value, FastUnitState):
                return NotImplemented
            soul = <FastUnitState>value
            break
    else:
        return None
    if soul.follow_up_charges <= 0:
        return None
    targets = [uid for uid in target_ids if _map_at(battle.units, uid).alive]
    if not targets:
        return None
    before = soul.follow_up_charges
    soul.follow_up_charges -= 1
    _emit_native(battle, "resource.changed", "soul.follow_up", soul.spec.unit_id,
                 soul.spec.unit_id, ["domain.resource", "trigger.reaction"],
                 amount={"resource": "follow_up_charges", "spent": 1},
                 state_change={"field": "follow_up_charges", "before": before,
                               "after": soul.follow_up_charges}, caused_by=[caused_by])
    _dispatch_attack(battle, soul, targets, "true", engine.CHARACTER_TUNING["soul"]["follow_up_quarters"],
                   mechanic_id="soul.follow_up", distribution="full" if len(targets) == 1 else "distributed",
                   target_shape="single" if len(targets) == 1 else "aoe", trigger_follow_up=False,
                   caused_by=[caused_by])
    return None


@lru_cache(maxsize=32768)
def _advance_ratio_state(long long cycle, tuple state):
    """Cache exact native transitions for recurring speed and progress states."""
    cdef long long n, d, speed, best_n = 0, best_d = 1
    cdef long long candidate_n, candidate_d, out_n, out_d
    cdef bint first = True
    cdef list updated = []
    for speed, n, d in state:
        candidate_n = d - n
        candidate_d = d * speed
        if first or candidate_n * best_d < best_n * candidate_d:
            best_n = candidate_n
            best_d = candidate_d
            first = False
    if best_n <= 0:
        best_n = 0
        best_d = 1
    else:
        _reduce_ratio(&best_n, &best_d)
    for speed, n, d in state:
        out_n = n * best_d + speed * best_n * d
        out_d = d * best_d
        _reduce_ratio(&out_n, &out_d)
        if abs(out_n) > _RATIO_LIMIT or out_d > _RATIO_LIMIT:
            return NotImplemented
        updated.append((out_n, out_d))
    return Fraction(best_n * cycle, best_d), tuple(updated)


cdef object _advance_units_native(object cycle_value, list moving):
    """Calculate a complete timeline step before committing any unit changes."""
    cdef FastUnitState unit
    cdef object uid, value, speed_value
    cdef list state = []
    if type(cycle_value) is not int or not 0 < cycle_value <= 1000000:
        return NotImplemented
    for uid, value, speed_value in moving:
        unit = <FastUnitState>value
        if (not unit._core.progress_native or type(speed_value) is not int
                or not 0 < speed_value <= 1000):
            return NotImplemented
        state.append((speed_value, unit._core.progress_n, unit._core.progress_d))
    return _advance_ratio_state(cycle_value, tuple(state))


cdef struct NativeTimelineEntry:
    long long speed, numerator, denominator, next_n, next_d
    bint moving


cdef object _ready_turns_compact(object battle):
    """Advance a compact battle directly through bounded native ratios."""
    cdef NativeEffectMap roster
    cdef FastUnitState unit
    cdef NativeTimelineEntry* entries = NULL
    cdef NativeEventLog log
    cdef object value, speed_value, cycle, old_time, new_time, log_obj, boundaries
    cdef list ready = []
    cdef Py_ssize_t i, size, count = 0
    cdef long long n, d, speed, candidate_n, candidate_d
    cdef long long best_n = 0, best_d = 1, out_n, out_d
    cdef bint first = True
    if (not _standard_battle(battle) or not battle.minimal_events or not battle.compact_events
            or type(battle.units) is not NativeEffectMap or battle.active_actor_id is not None):
        return NotImplemented
    log_obj = battle._event_log
    if type(log_obj) is not NativeEventLog:
        return NotImplemented
    roster = <NativeEffectMap>battle.units
    size = roster._values._size
    for i in range(size):
        value = roster._values._at(i)
        if type(value) is not FastUnitState:
            return NotImplemented
        unit = <FastUnitState>value
        if not unit._core.progress_native:
            return NotImplemented
        if unit.alive and unit._progress_ready():
            ready.append(roster._keys._at(i))
    if ready:
        return ready
    cycle = battle.cycle_value
    old_time = battle.elapsed_cycles
    if type(cycle) is not int or not 0 < cycle <= 1000000 or type(old_time) is not Fraction:
        return NotImplemented
    if not size:
        raise RuntimeError("No active unit has positive Speed")
    entries = <NativeTimelineEntry*>PyMem_Malloc(size * sizeof(NativeTimelineEntry))
    if entries == NULL:
        raise MemoryError()
    try:
        for i in range(size):
            entries[i].moving = False
            unit = <FastUnitState>roster._values._at(i)
            if not unit.alive:
                continue
            speed_value = unit.effective_speed
            if type(speed_value) is not int or not 0 < speed_value <= 1000:
                return NotImplemented
            speed = speed_value
            n = unit._core.progress_n
            d = unit._core.progress_d
            entries[i].moving = True
            entries[i].speed = speed
            entries[i].numerator = n
            entries[i].denominator = d
            candidate_n = d - n
            candidate_d = d * speed
            if first or candidate_n * best_d < best_n * candidate_d:
                best_n, best_d = candidate_n, candidate_d
                first = False
        if first:
            raise RuntimeError("No active unit has positive Speed")
        if best_n <= 0:
            best_n, best_d = 0, 1
        else:
            _reduce_ratio(&best_n, &best_d)
        # Validate every result before changing any unit.
        for i in range(size):
            if not entries[i].moving:
                continue
            n = entries[i].numerator
            d = entries[i].denominator
            out_n = n * best_d + entries[i].speed * best_n * d
            out_d = d * best_d
            _reduce_ratio(&out_n, &out_d)
            if abs(out_n) > _RATIO_LIMIT or out_d > _RATIO_LIMIT:
                return NotImplemented
            entries[i].next_n, entries[i].next_d = out_n, out_d
        new_time = old_time + Fraction(best_n * cycle, best_d)
        boundaries = new_time.numerator // new_time.denominator - old_time.numerator // old_time.denominator
        if boundaries < 0 or boundaries > 100000:
            return NotImplemented
        count = 2 * boundaries
        for i in range(size):
            if not entries[i].moving:
                continue
            unit = <FastUnitState>roster._values._at(i)
            unit._set_progress_ratio(entries[i].next_n, entries[i].next_d)
            if unit._progress_ready():
                ready.append(roster._keys._at(i))
                count += 1
        battle.elapsed_cycles = new_time
        log = <NativeEventLog>log_obj
        for i in range(count):
            log._records._append(engine._OMITTED_EVENT)
        _add_battle_sequence(battle, count)
        return ready
    finally:
        PyMem_Free(entries)


def ready_turns_fast(battle):
    """Advance the exact timeline using typed unit scans."""
    cdef FastUnitState unit
    cdef object uid, value, time_to_ready, progress, old_time, new_time
    cdef object first_boundary, last_boundary, boundary, native_step
    cdef list ready, moving, newly_ready
    cdef bint native_progress
    cdef object units = battle.units
    native_ready = _ready_turns_compact(battle)
    if native_ready is not NotImplemented:
        return native_ready
    if battle.active_actor_id is not None:
        raise ValueError("End the active turn before requesting a new one")
    while True:
        ready = []
        for uid, value in units.items():
            if not isinstance(value, FastUnitState):
                return NotImplemented
            unit = <FastUnitState>value
            if unit.alive and unit._progress_ready():
                ready.append(uid)
        if ready:
            return ready
        moving = []
        for uid, value in units.items():
            unit = <FastUnitState>value
            if unit.alive:
                moving.append((uid, unit, unit.effective_speed))
        if not moving:
            raise RuntimeError("No active unit has positive Speed")
        native_step = (_advance_units_native(battle.cycle_value, moving)
                       if battle.minimal_events and battle.compact_events else NotImplemented)
        native_progress = native_step is not NotImplemented
        if native_progress:
            time_to_ready, progress = native_step
        else:
            state = tuple((speed, unit.action_progress) for _, unit, speed in moving)
            time_to_ready, progress = advance_timeline_fast(battle.cycle_value, state)
        old_time = battle.elapsed_cycles
        new_time = old_time + time_to_ready
        newly_ready = []
        for (uid, value, _), progress_value in zip(moving, progress):
            unit = <FastUnitState>value
            if native_progress:
                if not unit._progress_ready() and progress_value[0] >= progress_value[1]:
                    newly_ready.append((uid, None))
                unit._set_progress_ratio(progress_value[0], progress_value[1])
            else:
                if unit.action_progress < 1 <= progress_value:
                    newly_ready.append((uid, progress_value))
                unit.action_progress = progress_value
        for uid, progress_value in newly_ready:
            if battle.minimal_events and battle.compact_events:
                _omit_native(battle)
                continue
            _emit_native(battle, "turn.ready", "system.turn", uid, uid,
                         ["domain.turn_order", "trigger.action"],
                         amount=(None if battle.minimal_events else
                                 {"action_progress": f"{progress_value.numerator}/{progress_value.denominator}"}))
        first_boundary = old_time.numerator // old_time.denominator + 1
        last_boundary = new_time.numerator // new_time.denominator
        for boundary in range(first_boundary, last_boundary + 1):
            battle.elapsed_cycles = Fraction(boundary)
            if battle.minimal_events and battle.compact_events:
                _omit_native(battle)
                _omit_native(battle)
                continue
            _emit_native(battle, "cycle.ended", "system.cycle", None, None,
                         ["domain.turn_order", "trigger.cycle_end"],
                         amount={"cycle_number": boundary}, cycle_number=boundary)
            _emit_native(battle, "cycle.started", "system.cycle", None, None,
                         ["domain.turn_order", "trigger.cycle_start"],
                         amount={"cycle_number": boundary + 1}, cycle_number=boundary + 1)
        battle.elapsed_cycles = new_time


def blast_scores_fast(tuple formation, tuple living):
    """Score blast centers in formation order without repeated list scans."""
    cdef set alive = set(living)
    cdef list scores = [], tied = []
    cdef Py_ssize_t index, size = len(formation), count, maximum = -1
    cdef object uid
    for uid in living:
        index = formation.index(uid)
        count = 1
        if index > 0 and formation[index - 1] in alive:
            count += 1
        if index + 1 < size and formation[index + 1] in alive:
            count += 1
        scores.append((uid, count))
        if count > maximum:
            maximum = count
            tied = [uid]
        elif count == maximum:
            tied.append(uid)
    return tuple(scores), tuple(tied)


cpdef object rune_ready_fast(battle, actor, name):
    """Check an equipped rune's cooldown through typed unit state."""
    cdef FastUnitState unit
    cdef object uid, strength
    if not isinstance(actor, FastUnitState):
        return NotImplemented
    unit = <FastUnitState>actor
    uid = unit.spec.unit_id
    strength = unit.spec._rune_strengths.get(name, 0)
    return (strength in (50, 100) and f"rune.{name}" not in unit.spec.disabled_mechanics
            and battle.rune_turns[uid] >= battle.rune_ready_at[uid].get(name, 0))


cpdef object rune_progress_fast(battle, actor, target, name, percent, sign):
    """Advance or delay a typed unit while retaining exact turn progress."""
    cdef FastUnitState source, unit
    cdef object before, uid, event
    if not isinstance(actor, FastUnitState) or not isinstance(target, FastUnitState):
        return NotImplemented
    source = <FastUnitState>actor
    unit = <FastUnitState>target
    before = unit.action_progress
    unit.action_progress += sign * Fraction(str(percent)) / 100
    uid = unit.spec.unit_id
    event = _emit_native(battle, "turn.progress_changed", f"rune.{name}", source.spec.unit_id, uid,
                         ["domain.turn_order",
                          "effect.action_advance" if sign > 0 else "effect.action_delay",
                          "trigger.reaction", f"target.{unit.spec.side}"],
                         amount={"action_advance_percent" if sign > 0 else "action_delay_percent": percent},
                         state_change={"field": "action_progress", "before": str(before),
                                       "after": str(unit.action_progress)})
    if before < 1 <= unit.action_progress:
        _emit_native(battle, "turn.ready", f"rune.{name}", uid, uid,
                     ["domain.turn_order", "trigger.reaction"], caused_by=[event])
    return event


cdef class _EffectFields:
    """Compact fields with dictionary-compatible access for state snapshots."""
    cdef public object source_id, mechanic_id, instance_id, percent
    cdef long long _remaining, _applied, _stacks
    cdef tuple _keys
    cdef object _mapping

    def copy(self):
        if self._mapping is not None:
            return self._mapping.copy()
        return {key: self[key] for key in self._keys}

    def __getitem__(self, key):
        if self._mapping is not None:
            return self._mapping[key]
        if key == "remaining_turns" and key in self._keys:
            return self._remaining
        if key == "applied_turn" and key in self._keys:
            return self._applied
        if key == "stacks" and key in self._keys:
            return self._stacks
        if key in self._keys:
            return getattr(self, key)
        raise KeyError(key)

    def __setitem__(self, key, value):
        if self._mapping is not None:
            self._mapping[key] = value
        elif key == "remaining_turns" and key in self._keys and _field_integer(value):
            self._remaining = value
        else:
            # Preserve dictionary behavior for uncommon external mutations.
            self._mapping = self.copy()
            self._mapping[key] = value

    def __richcmp__(self, other, int op):
        if op != 2 and op != 3:
            return NotImplemented
        if isinstance(other, _EffectFields):
            other = (<_EffectFields>other).copy()
        equal = self.copy() == other
        return equal if op == 2 else not equal


cdef inline bint _field_integer(object value):
    return type(value) is int and -1152921504606846976 <= value <= 1152921504606846976


cdef inline void _decrement_effect(object effect) except *:
    cdef _EffectFields fields
    if type(effect) is _EffectFields:
        fields = <_EffectFields>effect
        if fields._mapping is None and fields._remaining > -1152921504606846976:
            fields._remaining -= 1
            return
    effect["remaining_turns"] -= 1


cdef object _slow_record(object source, object mechanic, object percent, object turns):
    cdef _EffectFields record
    if not _field_integer(turns):
        return {"source_id": source, "mechanic_id": mechanic, "percent": percent, "remaining_turns": turns}
    record = _EffectFields.__new__(_EffectFields)
    record._keys = ("source_id", "mechanic_id", "percent", "remaining_turns")
    record.source_id, record.mechanic_id, record.percent = source, mechanic, percent
    record._remaining = turns
    return record


cdef object _bleed_record(object source, object instance):
    cdef _EffectFields record = _EffectFields.__new__(_EffectFields)
    record._keys = ("source_id", "instance_id")
    record.source_id, record.instance_id = source, instance
    return record


cdef object _pact_record(object turns, object applied, object instance):
    cdef _EffectFields record
    if not _field_integer(turns) or not _field_integer(applied):
        return {"remaining_turns": turns, "applied_turn": applied, "instance_id": instance}
    record = _EffectFields.__new__(_EffectFields)
    record._keys = ("remaining_turns", "applied_turn", "instance_id")
    record._remaining, record._applied, record.instance_id = turns, applied, instance
    return record


cdef object _glow_record(object stacks, object turns, object instance):
    cdef _EffectFields record
    if not _field_integer(stacks) or not _field_integer(turns):
        return {"stacks": stacks, "remaining_turns": turns, "instance_id": instance}
    record = _EffectFields.__new__(_EffectFields)
    record._keys = ("stacks", "remaining_turns", "instance_id")
    record._stacks, record._remaining, record.instance_id = stacks, turns, instance
    return record


cdef object _amplification_record(object source, object percent, object instance):
    cdef _EffectFields record = _EffectFields.__new__(_EffectFields)
    record._keys = ("source_id", "percent", "instance_id")
    record.source_id, record.percent, record.instance_id = source, percent, instance
    return record


cdef class _NativeEffect:
    """Base for native combat effects with dataclass-compatible equality."""
    def record(self):
        raise NotImplementedError

    def __richcmp__(self, other, int op):
        if op != 2 and op != 3:
            return NotImplemented
        if type(self) is not type(other):
            return NotImplemented
        equal = self.record() == other.record()
        return equal if op == 2 else not equal

cdef class NativeExposedStackState(_NativeEffect):
    cdef public long long remaining_turns
    cdef public object mark_instance_id
    cdef public object vulnerability_instance_id

    def __init__(self, remaining_turns, mark_instance_id, vulnerability_instance_id):
        self.remaining_turns = remaining_turns
        self.mark_instance_id = mark_instance_id
        self.vulnerability_instance_id = vulnerability_instance_id

    def record(self):
        return {
            "remaining_turns": self.remaining_turns,
            "mark_instance_id": self.mark_instance_id,
            "vulnerability_instance_id": self.vulnerability_instance_id,
        }

cdef class NativeVulnerabilityState(_NativeEffect):
    cdef public long long percent
    cdef public long long remaining_turns
    cdef public object instance_id
    cdef public object source_id

    def __init__(self, percent, remaining_turns, instance_id, source_id):
        self.percent = percent
        self.remaining_turns = remaining_turns
        self.instance_id = instance_id
        self.source_id = source_id

    def record(self):
        return {
            "percent": self.percent,
            "remaining_turns": self.remaining_turns,
            "instance_id": self.instance_id,
            "source_id": self.source_id,
        }

cdef class NativeShredState(_NativeEffect):
    cdef public object kind
    cdef public long long percent
    cdef public long long remaining_turns
    cdef public object instance_id
    cdef public object source_id
    cdef public object stack_group

    def __init__(self, kind, percent, remaining_turns, instance_id, source_id, stack_group=None):
        self.kind = kind
        self.percent = percent
        self.remaining_turns = remaining_turns
        self.instance_id = instance_id
        self.source_id = source_id
        self.stack_group = stack_group

    def record(self):
        return {
            "kind": self.kind,
            "percent": self.percent,
            "remaining_turns": self.remaining_turns,
            "instance_id": self.instance_id,
            "source_id": self.source_id,
            "stack_group": self.stack_group,
        }

cdef class NativeTimedAttackBoostState(_NativeEffect):
    cdef public long long percent
    cdef public long long remaining_turns
    cdef public object instance_id
    cdef public object source_id
    cdef public long long applied_turn

    def __init__(self, percent, remaining_turns, instance_id, source_id, applied_turn):
        self.percent = percent
        self.remaining_turns = remaining_turns
        self.instance_id = instance_id
        self.source_id = source_id
        self.applied_turn = applied_turn

    def record(self):
        return {
            "percent": self.percent,
            "remaining_turns": self.remaining_turns,
            "instance_id": self.instance_id,
            "source_id": self.source_id,
            "applied_turn": self.applied_turn,
        }

cdef class NativeTimedCriticalBoostState(_NativeEffect):
    cdef public long long remaining_turns
    cdef public object instance_id
    cdef public long long applied_turn

    def __init__(self, remaining_turns, instance_id, applied_turn):
        self.remaining_turns = remaining_turns
        self.instance_id = instance_id
        self.applied_turn = applied_turn

    def record(self):
        return {
            "remaining_turns": self.remaining_turns,
            "instance_id": self.instance_id,
            "applied_turn": self.applied_turn,
        }

cdef class NativeShieldState(_NativeEffect):
    cdef public long long amount
    cdef public object source_id
    cdef public object instance_id

    def __init__(self, amount, source_id, instance_id):
        self.amount = amount
        self.source_id = source_id
        self.instance_id = instance_id

    def record(self):
        return {
            "amount": self.amount,
            "source_id": self.source_id,
            "instance_id": self.instance_id,
        }

cdef class NativeTauntState(_NativeEffect):
    cdef public object source_id
    cdef public long long percent
    cdef public long long remaining_turns
    cdef public object instance_id

    def __init__(self, source_id, percent, remaining_turns, instance_id):
        self.source_id = source_id
        self.percent = percent
        self.remaining_turns = remaining_turns
        self.instance_id = instance_id

    def record(self):
        return {
            "source_id": self.source_id,
            "percent": self.percent,
            "remaining_turns": self.remaining_turns,
            "instance_id": self.instance_id,
        }

cdef class NativeReflectState(_NativeEffect):
    cdef public object source_id
    cdef public long long percent
    cdef public long long remaining_turns
    cdef public object instance_id
    cdef public long long applied_turn

    def __init__(self, source_id, percent, remaining_turns, instance_id, applied_turn):
        self.source_id = source_id
        self.percent = percent
        self.remaining_turns = remaining_turns
        self.instance_id = instance_id
        self.applied_turn = applied_turn

    def record(self):
        return {
            "source_id": self.source_id,
            "percent": self.percent,
            "remaining_turns": self.remaining_turns,
            "instance_id": self.instance_id,
            "applied_turn": self.applied_turn,
        }


_NATIVE_EFFECTS = {
    "ExposedStackState": (NativeExposedStackState, ('remaining_turns', 'mark_instance_id', 'vulnerability_instance_id'), ('remaining_turns',)),
    "VulnerabilityState": (NativeVulnerabilityState, ('percent', 'remaining_turns', 'instance_id', 'source_id'), ('percent', 'remaining_turns')),
    "ShredState": (NativeShredState, ('kind', 'percent', 'remaining_turns', 'instance_id', 'source_id', 'stack_group'), ('percent', 'remaining_turns')),
    "TimedAttackBoostState": (NativeTimedAttackBoostState, ('percent', 'remaining_turns', 'instance_id', 'source_id', 'applied_turn'), ('percent', 'remaining_turns', 'applied_turn')),
    "TimedCriticalBoostState": (NativeTimedCriticalBoostState, ('remaining_turns', 'instance_id', 'applied_turn'), ('remaining_turns', 'applied_turn')),
    "ShieldState": (NativeShieldState, ('amount', 'source_id', 'instance_id'), ('amount',)),
    "TauntState": (NativeTauntState, ('source_id', 'percent', 'remaining_turns', 'instance_id'), ('percent', 'remaining_turns')),
    "ReflectState": (NativeReflectState, ('source_id', 'percent', 'remaining_turns', 'instance_id', 'applied_turn'), ('percent', 'remaining_turns', 'applied_turn')),
}


cdef enum:
    _CHAR_UNKNOWN = -1
    _CHAR_SOUL
    _CHAR_DAWN
    _CHAR_DYLAN
    _CHAR_LUNA
    _CHAR_LOGAN
    _CHAR_LILY
    _CHAR_TSUNADE
    _CHAR_ANGEL
    _CHAR_AURORA
    _CHAR_SHADE
    _CHAR_TIGER
    _CHAR_UNICORN
    _CHAR_MONKEY
    _CHAR_GOBLIN
    _CHAR_SLIME
    _CHAR_BEAR


_CHARACTER_CODES = {
    "soul": _CHAR_SOUL, "dawn": _CHAR_DAWN, "dylan": _CHAR_DYLAN,
    "luna": _CHAR_LUNA, "logan": _CHAR_LOGAN, "lily": _CHAR_LILY,
    "tsunade": _CHAR_TSUNADE, "angel": _CHAR_ANGEL, "aurora": _CHAR_AURORA,
    "shade": _CHAR_SHADE, "tiger": _CHAR_TIGER, "unicorn": _CHAR_UNICORN,
    "monkey": _CHAR_MONKEY, "goblin": _CHAR_GOBLIN, "slime": _CHAR_SLIME,
    "bear": _CHAR_BEAR,
}

cdef enum:
    _ACT_UNKNOWN = -1
    _ACT_BASIC
    _ACT_ECLIPSE
    _ACT_ENHANCE
    _ACT_SPONSOR
    _ACT_FIRST_STRIKE
    _ACT_EXPOSED
    _ACT_ARCANE_ACID
    _ACT_BODY_SLAM
    _ACT_BLOOD_SHIELD
    _ACT_RADIANT_GLOW
    _ACT_TIDAL_WAVE

_ACTION_CODES = {
    "basic": _ACT_BASIC, "eclipse": _ACT_ECLIPSE, "enhance": _ACT_ENHANCE,
    "sponsor": _ACT_SPONSOR, "first_strike": _ACT_FIRST_STRIKE, "exposed": _ACT_EXPOSED,
    "arcane_acid": _ACT_ARCANE_ACID, "body_slam": _ACT_BODY_SLAM,
    "blood_shield": _ACT_BLOOD_SHIELD, "radiant_glow": _ACT_RADIANT_GLOW,
    "tidal_wave": _ACT_TIDAL_WAVE,
}


def _new_effect(name, *args, **kwargs):
    """Use native fields for ordinary effects and preserve unusual values."""
    cls, fields, integers = _NATIVE_EFFECTS[name]
    for field in integers:
        index = fields.index(field)
        value = args[index] if index < len(args) else kwargs.get(field)
        if type(value) is not int or not -1152921504606846976 <= value <= 1152921504606846976:
            return getattr(engine, name)(*args, **kwargs)
    return cls(*args, **kwargs)


cdef long long _STATUS_OTHER = -1152921504606846977


cdef struct NativeBattleCore:
    long long sequence, turn_counter, skill_points, max_skill_points, cycle_value


cdef class NativeBattleFields:
    """Store battle counters in C while retaining Python-facing properties."""
    cdef NativeBattleCore _battle_core
    cdef dict _battle_other

    def __cinit__(self):
        self._battle_other = {}

    cdef object _read_counter(self, long long value, str name):
        if value == _STATUS_OTHER:
            return self._battle_other[name]
        return value

    cdef long long _store_counter(self, object value, str name) except? -1152921504606846977:
        if type(value) is int and -1152921504606846976 <= value <= 1152921504606846976:
            self._battle_other.pop(name, None)
            return value
        self._battle_other[name] = value
        return _STATUS_OTHER

    @property
    def sequence(self):
        return self._read_counter(self._battle_core.sequence, "sequence")

    @sequence.setter
    def sequence(self, value):
        self._battle_core.sequence = self._store_counter(value, "sequence")

    @property
    def turn_counter(self):
        return self._read_counter(self._battle_core.turn_counter, "turn_counter")

    @turn_counter.setter
    def turn_counter(self, value):
        self._battle_core.turn_counter = self._store_counter(value, "turn_counter")

    @property
    def skill_points(self):
        return self._read_counter(self._battle_core.skill_points, "skill_points")

    @skill_points.setter
    def skill_points(self, value):
        self._battle_core.skill_points = self._store_counter(value, "skill_points")

    @property
    def max_skill_points(self):
        return self._read_counter(self._battle_core.max_skill_points, "max_skill_points")

    @max_skill_points.setter
    def max_skill_points(self, value):
        self._battle_core.max_skill_points = self._store_counter(value, "max_skill_points")

    @property
    def cycle_value(self):
        return self._read_counter(self._battle_core.cycle_value, "cycle_value")

    @cycle_value.setter
    def cycle_value(self, value):
        self._battle_core.cycle_value = self._store_counter(value, "cycle_value")


cdef void _add_battle_sequence(object battle, Py_ssize_t count) except *:
    cdef NativeBattleFields native
    if _standard_battle(battle) and isinstance(battle, NativeBattleFields):
        native = <NativeBattleFields>battle
        if (-1152921504606846976 < native._battle_core.sequence < 1152921504606846976
                and -1000000 <= count <= 1000000):
            native._battle_core.sequence += count
            return
    battle.sequence += count


cdef void _increment_battle_turn(object battle) except *:
    cdef NativeBattleFields native
    if _standard_battle(battle) and isinstance(battle, NativeBattleFields):
        native = <NativeBattleFields>battle
        if -1152921504606846976 <= native._battle_core.turn_counter < 1152921504606846976:
            native._battle_core.turn_counter += 1
            return
    battle.turn_counter += 1


cdef struct NativeStatusCore:
    long long stunned_turns
    long long desolated_prison_turns
    long long desolated_prison_applied_turn
    long long desolated_prison_trigger_turn
    long long magical_amplification_turns
    long long magical_amplification_applied_turn
    long long attack_boost_percent
    long long speed_boost_percent
    long long empowered_hydration_turns
    long long fortified_percent
    long long prismatic_field_turns
    long long prismatic_field_applied_turn
    long long next_basic_amplification_percent


cdef struct NativeUnitCore:
    int character_code
    bint native_stats
    long long attack_n, physical_n, magical_n
    long long hp_native, energy_native
    bint hp_is_native, energy_is_native
    long long progress_n, progress_d
    bint progress_native


cdef class FastUnitState:
    cdef NativeUnitCore _core
    cdef NativeStatusCore _status
    cdef object _status_other
    cdef object _spec
    # Python-facing metadata is refreshed when the immutable spec changes.
    cdef readonly object unit_id, side, character
    cdef readonly object base_hp, base_attack, base_speed
    cdef readonly object physical_defense, magical_defense, base_critical_chance
    cdef object _hp_other, _energy_other
    cdef object _progress_other, _progress_cache
    cdef public bint downed
    cdef public bint removed
    cdef public Py_ssize_t enhance_stacks
    cdef public Py_ssize_t follow_up_charges
    cdef public object basic_amplification_sources
    cdef public object next_magical_amplification_sources
    cdef public object ricochet_owner_id
    cdef public object stun_instance_id
    cdef public object marks
    cdef public object mark_instance_ids
    cdef public object exposed_stacks
    cdef public object vulnerability_effects
    cdef public object shred_effects
    cdef public Py_ssize_t meteor_shower_charges
    cdef public object meteor_shower_instance_id
    cdef public object shields
    cdef public object taunts
    cdef public object reflect_effects
    cdef public object timed_attack_boosts
    cdef public object timed_critical_boosts
    cdef public object blood_pact_boosts
    cdef public object desolated_prison_sources
    cdef public object magical_amplification_instance
    cdef public object slows
    cdef public Py_ssize_t tidal_wave_mode
    cdef public object bleed_stacks
    cdef public Py_ssize_t cosmic_veil_stacks
    cdef public object radiant_glow
    cdef public object field_attack_bonuses

    def __cinit__(self):
        self._status_other = {}

    @property
    def stunned_turns(self):
        if self._status.stunned_turns == _STATUS_OTHER:
            return self._status_other["stunned_turns"]
        return self._status.stunned_turns

    @stunned_turns.setter
    def stunned_turns(self, value):
        if type(value) is int and -1152921504606846976 <= value <= 1152921504606846976:
            self._status.stunned_turns = value
            self._status_other.pop("stunned_turns", None)
        else:
            self._status.stunned_turns = _STATUS_OTHER
            self._status_other["stunned_turns"] = value

    @property
    def desolated_prison_turns(self):
        if self._status.desolated_prison_turns == _STATUS_OTHER:
            return self._status_other["desolated_prison_turns"]
        return self._status.desolated_prison_turns

    @desolated_prison_turns.setter
    def desolated_prison_turns(self, value):
        if type(value) is int and -1152921504606846976 <= value <= 1152921504606846976:
            self._status.desolated_prison_turns = value
            self._status_other.pop("desolated_prison_turns", None)
        else:
            self._status.desolated_prison_turns = _STATUS_OTHER
            self._status_other["desolated_prison_turns"] = value

    @property
    def desolated_prison_applied_turn(self):
        if self._status.desolated_prison_applied_turn == _STATUS_OTHER:
            return self._status_other["desolated_prison_applied_turn"]
        return self._status.desolated_prison_applied_turn

    @desolated_prison_applied_turn.setter
    def desolated_prison_applied_turn(self, value):
        if type(value) is int and -1152921504606846976 <= value <= 1152921504606846976:
            self._status.desolated_prison_applied_turn = value
            self._status_other.pop("desolated_prison_applied_turn", None)
        else:
            self._status.desolated_prison_applied_turn = _STATUS_OTHER
            self._status_other["desolated_prison_applied_turn"] = value

    @property
    def desolated_prison_trigger_turn(self):
        if self._status.desolated_prison_trigger_turn == _STATUS_OTHER:
            return self._status_other["desolated_prison_trigger_turn"]
        return self._status.desolated_prison_trigger_turn

    @desolated_prison_trigger_turn.setter
    def desolated_prison_trigger_turn(self, value):
        if type(value) is int and -1152921504606846976 <= value <= 1152921504606846976:
            self._status.desolated_prison_trigger_turn = value
            self._status_other.pop("desolated_prison_trigger_turn", None)
        else:
            self._status.desolated_prison_trigger_turn = _STATUS_OTHER
            self._status_other["desolated_prison_trigger_turn"] = value

    @property
    def magical_amplification_turns(self):
        if self._status.magical_amplification_turns == _STATUS_OTHER:
            return self._status_other["magical_amplification_turns"]
        return self._status.magical_amplification_turns

    @magical_amplification_turns.setter
    def magical_amplification_turns(self, value):
        if type(value) is int and -1152921504606846976 <= value <= 1152921504606846976:
            self._status.magical_amplification_turns = value
            self._status_other.pop("magical_amplification_turns", None)
        else:
            self._status.magical_amplification_turns = _STATUS_OTHER
            self._status_other["magical_amplification_turns"] = value

    @property
    def magical_amplification_applied_turn(self):
        if self._status.magical_amplification_applied_turn == _STATUS_OTHER:
            return self._status_other["magical_amplification_applied_turn"]
        return self._status.magical_amplification_applied_turn

    @magical_amplification_applied_turn.setter
    def magical_amplification_applied_turn(self, value):
        if type(value) is int and -1152921504606846976 <= value <= 1152921504606846976:
            self._status.magical_amplification_applied_turn = value
            self._status_other.pop("magical_amplification_applied_turn", None)
        else:
            self._status.magical_amplification_applied_turn = _STATUS_OTHER
            self._status_other["magical_amplification_applied_turn"] = value

    @property
    def attack_boost_percent(self):
        if self._status.attack_boost_percent == _STATUS_OTHER:
            return self._status_other["attack_boost_percent"]
        return self._status.attack_boost_percent

    @attack_boost_percent.setter
    def attack_boost_percent(self, value):
        if type(value) is int and -1152921504606846976 <= value <= 1152921504606846976:
            self._status.attack_boost_percent = value
            self._status_other.pop("attack_boost_percent", None)
        else:
            self._status.attack_boost_percent = _STATUS_OTHER
            self._status_other["attack_boost_percent"] = value

    @property
    def speed_boost_percent(self):
        if self._status.speed_boost_percent == _STATUS_OTHER:
            return self._status_other["speed_boost_percent"]
        return self._status.speed_boost_percent

    @speed_boost_percent.setter
    def speed_boost_percent(self, value):
        if type(value) is int and -1152921504606846976 <= value <= 1152921504606846976:
            self._status.speed_boost_percent = value
            self._status_other.pop("speed_boost_percent", None)
        else:
            self._status.speed_boost_percent = _STATUS_OTHER
            self._status_other["speed_boost_percent"] = value

    @property
    def empowered_hydration_turns(self):
        if self._status.empowered_hydration_turns == _STATUS_OTHER:
            return self._status_other["empowered_hydration_turns"]
        return self._status.empowered_hydration_turns

    @empowered_hydration_turns.setter
    def empowered_hydration_turns(self, value):
        if type(value) is int and -1152921504606846976 <= value <= 1152921504606846976:
            self._status.empowered_hydration_turns = value
            self._status_other.pop("empowered_hydration_turns", None)
        else:
            self._status.empowered_hydration_turns = _STATUS_OTHER
            self._status_other["empowered_hydration_turns"] = value

    @property
    def fortified_percent(self):
        if self._status.fortified_percent == _STATUS_OTHER:
            return self._status_other["fortified_percent"]
        return self._status.fortified_percent

    @fortified_percent.setter
    def fortified_percent(self, value):
        if type(value) is int and -1152921504606846976 <= value <= 1152921504606846976:
            self._status.fortified_percent = value
            self._status_other.pop("fortified_percent", None)
        else:
            self._status.fortified_percent = _STATUS_OTHER
            self._status_other["fortified_percent"] = value

    @property
    def prismatic_field_turns(self):
        if self._status.prismatic_field_turns == _STATUS_OTHER:
            return self._status_other["prismatic_field_turns"]
        return self._status.prismatic_field_turns

    @prismatic_field_turns.setter
    def prismatic_field_turns(self, value):
        if type(value) is int and -1152921504606846976 <= value <= 1152921504606846976:
            self._status.prismatic_field_turns = value
            self._status_other.pop("prismatic_field_turns", None)
        else:
            self._status.prismatic_field_turns = _STATUS_OTHER
            self._status_other["prismatic_field_turns"] = value

    @property
    def prismatic_field_applied_turn(self):
        if self._status.prismatic_field_applied_turn == _STATUS_OTHER:
            return self._status_other["prismatic_field_applied_turn"]
        return self._status.prismatic_field_applied_turn

    @prismatic_field_applied_turn.setter
    def prismatic_field_applied_turn(self, value):
        if type(value) is int and -1152921504606846976 <= value <= 1152921504606846976:
            self._status.prismatic_field_applied_turn = value
            self._status_other.pop("prismatic_field_applied_turn", None)
        else:
            self._status.prismatic_field_applied_turn = _STATUS_OTHER
            self._status_other["prismatic_field_applied_turn"] = value

    @property
    def next_basic_amplification_percent(self):
        if self._status.next_basic_amplification_percent == _STATUS_OTHER:
            return self._status_other["next_basic_amplification_percent"]
        return self._status.next_basic_amplification_percent

    @next_basic_amplification_percent.setter
    def next_basic_amplification_percent(self, value):
        if type(value) is int and -1152921504606846976 <= value <= 1152921504606846976:
            self._status.next_basic_amplification_percent = value
            self._status_other.pop("next_basic_amplification_percent", None)
        else:
            self._status.next_basic_amplification_percent = _STATUS_OTHER
            self._status_other["next_basic_amplification_percent"] = value

    @property
    def spec(self):
        return self._spec

    @spec.setter
    def spec(self, value):
        cdef object stats = value.stats
        self._spec = value
        self.unit_id = value.unit_id
        self.side = value.side
        self.character = value.character
        self._core.character_code = _CHARACTER_CODES.get(self.character, _CHAR_UNKNOWN)
        self.base_hp = stats.hp
        self.base_attack = stats.attack
        self.base_speed = stats.speed
        self.physical_defense = stats.physical_defense
        self.magical_defense = stats.magical_defense
        self.base_critical_chance = stats.critical_chance
        self._core.native_stats = (
            type(stats.attack) is int and 0 <= stats.attack <= 1000000
            and type(stats.physical_defense) is int and abs(stats.physical_defense) <= 1000000
            and type(stats.magical_defense) is int and abs(stats.magical_defense) <= 1000000)
        if self._core.native_stats:
            self._core.attack_n = stats.attack
            self._core.physical_n = stats.physical_defense
            self._core.magical_n = stats.magical_defense

    cdef inline object _get_progress(self):
        if not self._core.progress_native:
            return self._progress_other
        if self._progress_cache is None:
            self._progress_cache = Fraction(self._core.progress_n, self._core.progress_d)
        return self._progress_cache

    cdef inline bint _progress_ready(self) except *:
        if self._core.progress_native:
            return self._core.progress_n >= self._core.progress_d
        return self._progress_other >= 1

    cdef inline void _set_progress_ratio(self, long long n, long long d) noexcept:
        self._core.progress_n = n
        self._core.progress_d = d
        self._core.progress_native = True
        self._progress_other = None
        self._progress_cache = None

    @property
    def action_progress(self):
        return self._get_progress()

    @action_progress.setter
    def action_progress(self, value):
        if (type(value) is Fraction and abs(value.numerator) <= _RATIO_LIMIT
                and value.denominator <= _RATIO_LIMIT):
            self._core.progress_n = value.numerator
            self._core.progress_d = value.denominator
            self._core.progress_native = True
            self._progress_other = None
            self._progress_cache = value
        else:
            self._progress_other = value
            self._core.progress_native = False
            self._progress_cache = None

    cdef inline object _get_hp(self):
        if self._core.hp_is_native:
            return self._core.hp_native
        return self._hp_other

    cdef inline object _get_energy(self):
        if self._core.energy_is_native:
            return self._core.energy_native
        return self._energy_other

    @property
    def current_hp(self):
        return self._get_hp()

    @current_hp.setter
    def current_hp(self, value):
        if type(value) is int and -1152921504606846976 <= value <= 1152921504606846976:
            self._core.hp_native = value
            self._core.hp_is_native = True
            self._hp_other = None
        else:
            self._hp_other = value
            self._core.hp_is_native = False

    @property
    def energy(self):
        return self._get_energy()

    @energy.setter
    def energy(self, value):
        if type(value) is int and -1152921504606846976 <= value <= 1152921504606846976:
            self._core.energy_native = value
            self._core.energy_is_native = True
            self._energy_other = None
        else:
            self._energy_other = value
            self._core.energy_is_native = False

    def __init__(self, spec, current_hp, energy, *, follow_up_charges=0,
                 cosmic_veil_stacks=0, speed_boost_percent=0, fortified_percent=0):
        global engine, rune_module, enemy_module
        if engine is None:
            import two_tone
            import rune_combat
            engine = two_tone
            rune_module = rune_combat
        if enemy_module is None:
            import enemy_controller
            enemy_module = enemy_controller
        self.spec = spec
        self.current_hp = current_hp
        self.energy = energy
        self.action_progress = Fraction(0)
        self.downed = False
        self.removed = False
        self.stunned_turns = 0
        self.enhance_stacks = 0
        self.follow_up_charges = follow_up_charges
        self.next_basic_amplification_percent = 0
        self.basic_amplification_sources = NativeEffectVector()
        self.next_magical_amplification_sources = NativeEffectVector()
        self.ricochet_owner_id = None
        self.stun_instance_id = None
        self.marks = NativeEffectMap()
        self.mark_instance_ids = NativeEffectMap()
        self.exposed_stacks = NativeEffectVector()
        self.vulnerability_effects = NativeEffectVector()
        self.shred_effects = NativeEffectVector()
        self.meteor_shower_charges = 0
        self.meteor_shower_instance_id = None
        self.shields = NativeEffectVector()
        self.taunts = NativeEffectVector()
        self.reflect_effects = NativeEffectVector()
        self.timed_attack_boosts = NativeEffectVector()
        self.timed_critical_boosts = NativeEffectVector()
        self.blood_pact_boosts = NativeEffectMap()
        self.desolated_prison_turns = 0
        self.desolated_prison_applied_turn = -1
        self.desolated_prison_trigger_turn = -1
        self.desolated_prison_sources = NativeEffectSet()
        self.magical_amplification_turns = 0
        self.magical_amplification_applied_turn = -1
        self.magical_amplification_instance = None
        self.attack_boost_percent = 0
        self.speed_boost_percent = speed_boost_percent
        self.slows = NativeEffectVector()
        self.tidal_wave_mode = 0
        self.empowered_hydration_turns = 0
        self.fortified_percent = fortified_percent
        self.bleed_stacks = NativeEffectVector()
        self.cosmic_veil_stacks = cosmic_veil_stacks
        self.radiant_glow = NativeEffectMap()
        self.prismatic_field_turns = 0
        self.prismatic_field_applied_turn = -1
        self.field_attack_bonuses = NativeEffectMap()

    @property
    def effective_critical_chance(self) -> int | float:
        if not self.timed_critical_boosts:
            return self.base_critical_chance
        bonus = engine.CHARACTER_TUNING["dylan"]["critical_boost"] * len(self.timed_critical_boosts)
        return engine._scaled_percent(self.base_critical_chance, 100 + bonus)

    @property
    def effective_attack(self) -> int:
        cdef long long boost_native = 0
        cdef Py_ssize_t i
        cdef object item
        cdef NativeEffectVector effects
        if not self.attack_boost_percent and not self.timed_attack_boosts and not self.field_attack_bonuses:
            return self.base_attack
        # Keep the common additive boost calculation in C. Fall back for
        # externally supplied effects or values outside the bounded range.
        if (self._core.native_stats and type(self.attack_boost_percent) is int
                and -10000 <= self.attack_boost_percent <= 10000
                and isinstance(self.timed_attack_boosts, NativeEffectVector)
                and isinstance(self.field_attack_bonuses, NativeEffectMap)):
            boost_native = self.attack_boost_percent
            effects = <NativeEffectVector>self.timed_attack_boosts
            for i in range(effects._size):
                item = effects._at(i)
                if not isinstance(item, NativeTimedAttackBoostState):
                    break
                if not -10000 <= (<NativeTimedAttackBoostState>item).percent <= 10000:
                    break
                boost_native += (<NativeTimedAttackBoostState>item).percent
            else:
                for item in self.field_attack_bonuses.values():
                    if type(item) is not int or not -10000 <= item <= 10000:
                        break
                    boost_native += item
                else:
                    if -1000000 <= boost_native <= 1000000:
                        return _round_signed_ratio(self._core.attack_n * (100 + boost_native), 100)
        boost = (self.attack_boost_percent + sum(b.percent for b in self.timed_attack_boosts)
                 + sum(self.field_attack_bonuses.values()))
        return engine.round_ratio(self.base_attack * (100 + boost), 100)

    @property
    def effective_speed(self) -> int:
        if not self.slows and not self.speed_boost_percent:
            return max(1, self.base_speed)
        slow = sum(effect["percent"] for effect in self.slows)
        return max(1, engine.round_ratio(self.base_speed * (100 + self.speed_boost_percent - slow), 100))

    @property
    def effective_defenses(self) -> tuple[int, int]:
        cdef NativeEffectVector effects
        cdef NativeShredState shred
        cdef Py_ssize_t i
        cdef long long physical = 0, magical = 0
        cdef object item
        if not self.shred_effects:
            return self.physical_defense, self.magical_defense
        if self._core.native_stats and isinstance(self.shred_effects, NativeEffectVector):
            effects = <NativeEffectVector>self.shred_effects
            for i in range(effects._size):
                item = effects._at(i)
                if not isinstance(item, NativeShredState):
                    break
                shred = <NativeShredState>item
                if not -10000 <= shred.percent <= 10000:
                    break
                if shred.kind in ("both", "physical"):
                    physical += shred.percent
                if shred.kind in ("both", "magical"):
                    magical += shred.percent
                if abs(physical) > 1000000 or abs(magical) > 1000000:
                    break
            else:
                return (_round_signed_ratio(self._core.physical_n * (100 - physical), 100),
                        _round_signed_ratio(self._core.magical_n * (100 - magical), 100))
        physical_obj = sum(e.percent for e in self.shred_effects if e.kind in ("both", "physical"))
        magical_obj = sum(e.percent for e in self.shred_effects if e.kind in ("both", "magical"))
        return (engine.shredded_defense(self.physical_defense, physical_obj),
                engine.shredded_defense(self.magical_defense, magical_obj))

    @property
    def damage_attack(self) -> int:
        """Attack value for damage calculations, including Armored Assault."""
        strength = self.spec.armored_assault_strength
        attack = self.effective_attack
        if strength not in (50, 100) or "rune.armored_assault" in self.spec.disabled_mechanics:
            return attack
        tuning = engine.RUNE_TUNING["armored_assault"]
        physical, magical = self.effective_defenses
        budget = tuning["budget_per_damage_point"]
        multiplier = tuning["defense_multiplier_halves" if strength == 100
                            else "two_piece_defense_multiplier_halves"]
        return engine.round_ratio((physical + magical) * multiplier * budget
                           + 2 * attack * tuning["attack_budget_per_point"], 2 * budget)

    @property
    def vulnerability_percent(self) -> int:
        cdef NativeEffectVector effects
        cdef Py_ssize_t i
        cdef long long total = 0
        cdef object item
        if not self.vulnerability_effects:
            return 0
        if isinstance(self.vulnerability_effects, NativeEffectVector):
            effects = <NativeEffectVector>self.vulnerability_effects
            for i in range(effects._size):
                item = effects._at(i)
                if (not isinstance(item, NativeVulnerabilityState)
                        or not -10000 <= (<NativeVulnerabilityState>item).percent <= 10000):
                    break
                total += (<NativeVulnerabilityState>item).percent
            else:
                return total
        return sum(effect.percent for effect in self.vulnerability_effects)

    @property
    def alive(self) -> bool:
        return not self.downed and not self.removed


def living_ids_fast(object units, object formation):
    """Collect living IDs with direct Cython state access."""
    cdef object uid, value
    cdef FastUnitState unit
    cdef list living = []
    for uid in formation:
        value = units[uid]
        if not isinstance(value, FastUnitState):
            return NotImplemented
        unit = <FastUnitState>value
        if not unit.downed and not unit.removed:
            living.append(uid)
    return living


def outcome_fast(object units, object formation):
    """Check victory in formation order using typed state fields."""
    cdef object uid, value, side
    cdef FastUnitState unit
    for side in ("enemy", "ally"):
        for uid in formation[side]:
            value = units[uid]
            if not isinstance(value, FastUnitState):
                return NotImplemented
            unit = <FastUnitState>value
            if not unit.downed and not unit.removed:
                break
        else:
            return "ally_victory" if side == "enemy" else "enemy_victory"
    return None


cdef inline long long _round_positive_ratio(long long n, long long d) noexcept:
    cdef long long q = n // d
    cdef long long r = n % d
    return q + (r >= d - r)


cdef object _defense_damage(FastUnitState actor, FastUnitState target,
                            object amount, object damage_type):
    """Calculate ordinary defense with bounded integers and exact rounding."""
    cdef object attack_obj
    cdef object physical, magical, physical_pen, magical_pen, ignore_obj
    cdef long long attack, defense_twice, ignore, numerator, denominator, raw
    if damage_type == "true":
        return amount
    # Most hits have no temporary stat effects or penetration. Keep this
    # calculation in C and retain the general path for every other case.
    if (actor._core.native_stats and target._core.native_stats
            and not actor.attack_boost_percent and not actor.timed_attack_boosts
            and not actor.field_attack_bonuses and not target.shred_effects
            and actor._spec.armored_assault_strength not in (50, 100)
            and type(amount) is int and 0 <= amount <= 1000000):
        attack = actor._core.attack_n
        if attack == 0:
            return amount
        physical_pen, magical_pen = actor._spec.penetration()
        ignore_obj = actor._spec.defense_ignore_percent
        if (not physical_pen and not magical_pen and type(ignore_obj) is int
                and abs(ignore_obj) <= 10000):
            if damage_type == "physical":
                defense_twice = 2 * target._core.physical_n
            elif damage_type == "magical":
                defense_twice = 2 * target._core.magical_n
            elif damage_type == "mixed" or damage_type == "mixed_true":
                defense_twice = target._core.physical_n + target._core.magical_n
            else:
                return NotImplemented
            ignore = ignore_obj
            raw = amount
            denominator = attack * 200
            numerator = denominator - defense_twice * (100 - ignore)
            if numerator < 0:
                numerator = 0
            if damage_type == "mixed_true":
                numerator += denominator
                denominator *= 2
            return _round_positive_ratio(raw * numerator, denominator)
    attack_obj = actor.damage_attack
    if damage_type == "true" or attack_obj == 0:
        return amount
    if (type(attack_obj) is not int or not 0 < attack_obj <= 1000000
            or type(amount) is not int or not 0 <= amount <= 1000000):
        return NotImplemented
    physical, magical = target.effective_defenses
    physical_pen, magical_pen = actor.spec.penetration()
    if physical_pen or magical_pen:
        physical, magical = engine.penetrated_defenses(
            target.physical_defense, target.magical_defense,
            physical, magical, physical_pen, magical_pen)
    ignore_obj = actor.spec.defense_ignore_percent
    if (type(physical) is not int or type(magical) is not int
            or type(ignore_obj) is not int or abs(physical) > 1000000
            or abs(magical) > 1000000 or abs(ignore_obj) > 10000):
        return NotImplemented
    if damage_type == "physical":
        defense_twice = 2 * physical
    elif damage_type == "magical":
        defense_twice = 2 * magical
    elif damage_type == "mixed" or damage_type == "mixed_true":
        defense_twice = physical + magical
    else:
        return NotImplemented
    attack = attack_obj
    ignore = ignore_obj
    raw = amount
    denominator = attack * 200
    numerator = denominator - defense_twice * (100 - ignore)
    if numerator < 0:
        numerator = 0
    if damage_type == "mixed_true":
        numerator += denominator
        denominator *= 2
    return _round_positive_ratio(raw * numerator, denominator)


cdef object _shadow_bonus_native(object battle):
    cdef object sources = battle._shadow_cast_sources
    cdef object source
    cdef Py_ssize_t i, count = 0
    cdef long long boost
    if type(sources) is tuple:
        for i in range(len(sources)):
            source = sources[i]
            if not isinstance(source, FastUnitState):
                break
            if not (<FastUnitState>source).downed and not (<FastUnitState>source).removed:
                count += 1
        else:
            if _tuning_integer(engine.CHARACTER_TUNING, "shade", "proc_boost", &boost):
                return boost * count
            return engine.CHARACTER_TUNING["shade"]["proc_boost"] * count
    return engine.CHARACTER_TUNING["shade"]["proc_boost"] * sum(
        source.alive for source in sources)


cdef object _critical_damage_typed(object battle, FastUnitState actor, object amount):
    """Resolve a hit's critical roll without re-entering each combat hook."""
    cdef object chance, bonus, source, strength, multiplier, damage_bonus
    cdef long long numerator, native_bonus
    cdef bint critical
    if amount <= 0:
        return amount, False
    chance = actor.effective_critical_chance
    if actor.side == "ally" and battle._shadow_cast_sources:
        bonus = _shadow_bonus_native(battle)
        if bonus:
            chance = engine._scaled_percent(chance, 100 + bonus)
    critical = chance >= 100 or (chance > 0 and _randint(battle.critical_rng, 1, 400) <= round(chance * 4))
    if not critical:
        return amount, False
    strength = actor.spec.sharpness_strength
    if strength not in (50, 100) or "rune.sharpness" in actor.spec.disabled_mechanics:
        if type(amount) is int and 0 < amount <= 100000000:
            return _round_signed_ratio((<long long>amount) * 3, 2), True
        multiplier = engine._critical_multiplier_for(0, 0)
    else:
        if (type(amount) is int and 0 < amount <= 100000000 and type(strength) is int
                and _tuning_integer(engine.RUNE_TUNING, "sharpness", "critical_damage", &native_bonus)
                and -100 <= native_bonus <= 10000):
            numerator = 3 * (10000 + native_bonus * strength)
            return _round_signed_ratio((<long long>amount) * numerator, 20000), True
        damage_bonus = engine.RUNE_TUNING["sharpness"]["critical_damage"]
        # The multiplier is 3 * (10000 + bonus * strength) / 20000.
        # Read tuning on each hit so live balance changes remain visible.
        if (type(amount) is int and 0 < amount <= 100000000
                and type(strength) is int and type(damage_bonus) is int
                and -100 <= damage_bonus <= 10000):
            numerator = 3 * (10000 + (<long long>damage_bonus) * strength)
            return _round_signed_ratio((<long long>amount) * numerator, 20000), True
        multiplier = engine._critical_multiplier_for(strength, damage_bonus)
    return engine.round_ratio(amount * multiplier.numerator, multiplier.denominator), True


cdef inline bint _standard_battle(object battle):
    global _battle_type, _phase1_type
    if _battle_type is None:
        if engine is None or enemy_module is None:
            return False
        _battle_type = engine.Battle
        _phase1_type = enemy_module.Phase1Battle
    return type(battle) is _battle_type or type(battle) is _phase1_type


cdef object _absorb_integer_shields(object battle, NativeEffectVector shields, long long remaining):
    cdef NativeShieldState shield
    cdef object item
    cdef Py_ssize_t i, j
    cdef long long absorbed
    # Validate before changing any pools so unusual external effects can
    # still use the general implementation.
    for i in range(shields._size):
        item = shields._at(i)
        if type(item) is not NativeShieldState or (<NativeShieldState>item).amount < 0:
            return NotImplemented
        for j in range(i):
            if shields._at(j) is item:
                return NotImplemented
    i = 0
    while i < shields._size and remaining > 0:
        shield = <NativeShieldState>shields._at(i)
        absorbed = min(shield.amount, remaining)
        shield.amount -= absorbed
        remaining -= absorbed
        # Shield absorption events are omitted in compact minimal mode.
        _omit_native(battle)
        if shield.amount == 0:
            shields._pop(i)
        else:
            i += 1
    return remaining


cdef object _absorb_shields_fast(object battle, FastUnitState target,
                                 object damage, object caused_by):
    """Consume shield pools in source order, preserving event IDs."""
    cdef object shield, absorbed, before, remaining = damage
    cdef object shields = target.shields
    if not shields:
        return remaining
    if (_standard_battle(battle) and battle.minimal_events and battle.compact_events
            and type(shields) is NativeEffectVector and type(damage) is int
            and 0 < damage <= 1152921504606846976):
        result = _absorb_integer_shields(battle, <NativeEffectVector>shields, damage)
        if result is not NotImplemented:
            return result
    for shield in shields[:]:
        if remaining <= 0:
            break
        absorbed = min(shield.amount, remaining)
        before = shield.amount
        shield.amount -= absorbed
        remaining -= absorbed
        _emit_native(battle, "shield.absorbed", "status.shield", shield.source_id,
                     target.spec.unit_id, ["domain.health", "effect.shield"],
                     amount={"absorbed": absorbed, "unit": "HP"},
                     state_change={"field": "shield_pool", "before": before,
                                   "after": shield.amount},
                     caused_by=[caused_by, shield.instance_id],
                     effect_instance_id=shield.instance_id)
        if shield.amount == 0:
            shields.remove(shield)
    return remaining


cpdef object absorb_shields_fast(battle, target, damage, caused_by):
    if not isinstance(target, FastUnitState):
        return NotImplemented
    return _absorb_shields_fast(battle, <FastUnitState>target, damage, caused_by)


cdef bint _valid_status_vector(object values, int kind) except -1:
    cdef NativeEffectVector vector
    cdef NativeExposedStackState exposed
    cdef NativeShredState shred
    cdef NativeVulnerabilityState vulnerability
    cdef object value, instance
    cdef set seen = set()
    cdef Py_ssize_t i
    if type(values) is not NativeEffectVector:
        return False
    vector = <NativeEffectVector>values
    for i in range(vector._size):
        value = vector._at(i)
        if kind == 0:
            if type(value) is not NativeExposedStackState:
                return False
            exposed = <NativeExposedStackState>value
            if exposed.remaining_turns <= -1152921504606846976:
                return False
            instance = exposed.mark_instance_id
        elif kind == 1:
            if type(value) is not NativeShredState:
                return False
            shred = <NativeShredState>value
            if shred.remaining_turns <= -1152921504606846976 or type(shred.kind) is not str:
                return False
            instance = shred.instance_id
        else:
            if type(value) is not NativeVulnerabilityState:
                return False
            vulnerability = <NativeVulnerabilityState>value
            if vulnerability.remaining_turns <= -1152921504606846976:
                return False
            instance = vulnerability.instance_id
        # Distinct IDs make removal by position equivalent to removal by
        # value. Preserve the general path for externally duplicated effects.
        if type(instance) is not str or instance in seen:
            return False
        seen.add(instance)
    return True


cdef bint _tick_native_statuses(object battle, FastUnitState unit) except -1:
    cdef NativeEffectMap marks, instances
    cdef NativeEffectVector exposed, shreds, vulnerabilities
    cdef NativeExposedStackState stack
    cdef NativeShredState shred
    cdef NativeVulnerabilityState vulnerability
    cdef NativeEventLog log
    cdef object key, value, log_obj
    cdef Py_ssize_t i, slot, count = 0
    cdef long long remaining
    if (not _standard_battle(battle) or not battle.minimal_events or not battle.compact_events
            or type(unit) is not FastUnitState or type(unit.marks) is not NativeEffectMap
            or type(unit.mark_instance_ids) is not NativeEffectMap):
        return False
    log_obj = battle._event_log
    if type(log_obj) is not NativeEventLog:
        return False
    if not _valid_status_vector(unit.exposed_stacks, 0):
        return False
    if not _valid_status_vector(unit.shred_effects, 1):
        return False
    if not _valid_status_vector(unit.vulnerability_effects, 2):
        return False
    marks = <NativeEffectMap>unit.marks
    instances = <NativeEffectMap>unit.mark_instance_ids
    for i in range(marks._keys._size):
        key = marks._keys._at(i)
        value = marks._values._at(i)
        if type(key) is not str or not _field_integer(value) or value <= -1152921504606846976:
            return False
    i = 0
    while i < marks._keys._size:
        key = marks._keys._at(i)
        remaining = marks._values._at(i)
        remaining -= 1
        count += 1
        if remaining <= 0:
            marks._delete_at(i)
            slot = instances._find(key)
            if slot >= 0:
                instances._delete_at(slot)
            if key == "ricochet":
                unit.ricochet_owner_id = None
            count += 1
        else:
            marks._replace_at(i, remaining)
            i += 1
    exposed = <NativeEffectVector>unit.exposed_stacks
    i = 0
    while i < exposed._size:
        stack = <NativeExposedStackState>exposed._at(i)
        stack.remaining_turns -= 1
        count += 1
        if stack.remaining_turns <= 0:
            exposed._pop(i)
            count += 1
        else:
            i += 1
    shreds = <NativeEffectVector>unit.shred_effects
    i = 0
    while i < shreds._size:
        shred = <NativeShredState>shreds._at(i)
        shred.remaining_turns -= 1
        count += 1
        if shred.remaining_turns <= 0:
            shreds._pop(i)
            count += 1
        else:
            i += 1
    vulnerabilities = <NativeEffectVector>unit.vulnerability_effects
    i = 0
    while i < vulnerabilities._size:
        vulnerability = <NativeVulnerabilityState>vulnerabilities._at(i)
        vulnerability.remaining_turns -= 1
        count += 1
        if vulnerability.remaining_turns <= 0:
            vulnerabilities._pop(i)
            count += 1
        else:
            i += 1
    if count:
        log = <NativeEventLog>log_obj
        omitted = engine._OMITTED_EVENT
        for i in range(count):
            log._records._append(omitted)
        _add_battle_sequence(battle, count)
    return True


def tick_statuses_fast(battle, target):
    """Tick marks, shred, and vulnerability in reference event order."""
    cdef FastUnitState unit
    cdef object mark_id, remaining, after, instance_id
    if not isinstance(target, FastUnitState):
        return False
    unit = <FastUnitState>target
    if _tick_native_statuses(battle, unit):
        return True
    for mark_id, remaining in list(unit.marks.items()):
        after = remaining - 1
        instance_id = unit.mark_instance_ids.get(mark_id)
        unit.marks[mark_id] = after
        _emit_native(battle, "status.ticked", f"status.{mark_id}", unit.spec.unit_id,
                     unit.spec.unit_id, ["domain.status", "effect.mark", "trigger.turn_start"],
                     amount={"remaining": after, "unit": "target_turns"},
                     state_change={"field": f"marks.{mark_id}", "before": remaining, "after": after},
                     duration={"value": remaining, "unit": "target_turns",
                               "tick_at": "turn_start", "remaining": after},
                     effect_instance_id=instance_id)
        if after <= 0:
            del unit.marks[mark_id]
            unit.mark_instance_ids.pop(mark_id, None)
            if mark_id == "ricochet":
                unit.ricochet_owner_id = None
            _emit_native(battle, "status.expired", f"status.{mark_id}", unit.spec.unit_id,
                         unit.spec.unit_id, ["domain.status", "effect.mark"],
                         amount={"reason": "duration_elapsed"},
                         duration={"value": remaining, "unit": "target_turns",
                                   "tick_at": "turn_start", "remaining": 0},
                         effect_instance_id=instance_id)
    for stack in list(unit.exposed_stacks):
        before = stack.remaining_turns
        stack.remaining_turns -= 1
        _emit_native(battle, "status.ticked", "luna.exposed", unit.spec.unit_id,
                   unit.spec.unit_id,
                   ["domain.status", "effect.mark", "trigger.turn_start"],
                   amount={"mark": "exposed", "remaining": stack.remaining_turns,
                           "unit": "target_turns"},
                   duration={"value": before, "unit": "target_turns",
                             "tick_at": "turn_start", "remaining": stack.remaining_turns},
                   effect_instance_id=stack.mark_instance_id)
        if stack.remaining_turns <= 0:
            unit.exposed_stacks.remove(stack)
            _emit_native(battle, "status.expired", "luna.exposed", unit.spec.unit_id,
                       unit.spec.unit_id, ["domain.status", "effect.mark"],
                       amount={"mark": "exposed", "reason": "duration_elapsed"},
                       duration={"value": before, "unit": "target_turns",
                                 "tick_at": "turn_start", "remaining": 0},
                       effect_instance_id=stack.mark_instance_id)
    for effect in list(unit.shred_effects):
        before = effect.remaining_turns
        effect.remaining_turns -= 1
        tags = ["domain.status", "effect.debuff", "effect.shred"]
        if effect.kind in {"both", "physical"}:
            tags.append("effect.physical_shred")
        if effect.kind in {"both", "magical"}:
            tags.append("effect.magical_shred")
        _emit_native(battle, "status.ticked", "status.shred", unit.spec.unit_id,
                   unit.spec.unit_id, [*tags, "trigger.turn_start"],
                   amount={"shred_kind": effect.kind, "shred_percent": effect.percent,
                           "remaining": effect.remaining_turns},
                   duration={"value": before, "unit": "target_turns",
                             "tick_at": "turn_start", "remaining": effect.remaining_turns},
                   effect_instance_id=effect.instance_id)
        if effect.remaining_turns <= 0:
            defenses_before = unit.effective_defenses
            unit.shred_effects.remove(effect)
            _emit_native(battle, "status.expired", "status.shred", unit.spec.unit_id,
                       unit.spec.unit_id, tags,
                       amount={"shred_kind": effect.kind, "shred_percent": effect.percent,
                               "reason": "duration_elapsed"},
                       state_change={"field": "defenses", "before": list(defenses_before),
                                     "after": list(unit.effective_defenses)},
                       duration={"value": before, "unit": "target_turns",
                                 "tick_at": "turn_start", "remaining": 0},
                       effect_instance_id=effect.instance_id)
    for effect in list(unit.vulnerability_effects):
        before_vulnerability = unit.vulnerability_percent
        before = effect.remaining_turns
        effect.remaining_turns -= 1
        _emit_native(battle, "status.ticked", "status.vulnerability", unit.spec.unit_id,
                   unit.spec.unit_id,
                   ["domain.status", "effect.debuff", "trigger.turn_start"],
                   amount={"vulnerability_percent": effect.percent,
                           "remaining": effect.remaining_turns,
                           "unit": "target_turns"},
                   duration={"value": before, "unit": "target_turns",
                             "tick_at": "turn_start", "remaining": effect.remaining_turns},
                   effect_instance_id=effect.instance_id)
        if effect.remaining_turns <= 0:
            unit.vulnerability_effects.remove(effect)
            _emit_native(battle, "status.expired", "status.vulnerability", unit.spec.unit_id,
                       unit.spec.unit_id, ["domain.status", "effect.debuff"],
                       amount={"vulnerability_percent": effect.percent,
                               "reason": "duration_elapsed"},
                       state_change={"field": "vulnerability_percent",
                                     "before": before_vulnerability,
                                     "after": unit.vulnerability_percent},
                       duration={"value": before, "unit": "target_turns",
                                 "tick_at": "turn_start", "remaining": 0},
                       effect_instance_id=effect.instance_id)
    return True


cpdef object resolve_lethality_fast(battle, actor, target, was_marked, caused_by, critical):
    """Resolve Dylan's mark and execution using typed unit state."""
    cdef FastUnitState source, victim
    cdef object threshold, before, instance_id
    if not isinstance(actor, FastUnitState) or not isinstance(target, FastUnitState):
        return False
    source = <FastUnitState>actor
    victim = <FastUnitState>target
    if not victim.alive:
        return True
    if was_marked:
        threshold = engine.CHARACTER_TUNING["dylan"][
            "critical_execute_threshold" if critical else "execute_threshold"]
        if victim._get_hp() * 100 <= victim.spec.stats.hp * threshold:
            before = victim._get_hp()
            victim.current_hp = 0
            victim.removed = True
            _emit_native(battle, "unit.removed", "dylan.lethality", source.spec.unit_id,
                         victim.spec.unit_id,
                         ["domain.health", "effect.mark", "effect.execute",
                          "effect.knockout", "metric.units_knocked_out"],
                         amount={"threshold_percent": threshold, "reason": "execute",
                                 "critical": critical},
                         state_change={"field": "current_hp", "before": before, "after": 0},
                         caused_by=[caused_by])
            _dispatch_extra__remove_source_taunts(battle, victim)
        return True
    instance_id = _emit_native(battle,
        "status.applied", "dylan.lethality", source.spec.unit_id, victim.spec.unit_id,
        ["domain.status", "effect.mark", "target.enemy"],
        amount={"mark": "lethality", "duration": 2, "unit": "target_turns"},
        state_change={"field": "marks.lethality", "before": 0, "after": 2},
        duration={"value": 2, "unit": "target_turns", "tick_at": "turn_start", "remaining": 2})
    victim.marks["lethality"] = 2
    victim.mark_instance_ids["lethality"] = instance_id
    return True


cdef tuple _resolve_hit_native(object battle, FastUnitState actor, FastUnitState target,
                               object amount, object damage_type, object action_id):
    cdef object after_defense, defense_factor, vulnerability, fortified
    cdef object after_vulnerability, before_critical, final_damage
    cdef object remaining_damage, applied, knockout = None
    cdef long long damage_native, applied_native, n, v, f
    cdef bint critical, knocked_out
    after_defense = _defense_damage(actor, target, amount, damage_type)
    if after_defense is NotImplemented:
        after_defense, defense_factor = _dispatch_extra__apply_defense(battle, actor, target, amount, damage_type)
    vulnerability = target.vulnerability_percent
    fortified = min(50, target.fortified_percent)
    if (type(after_defense) is int and -100000000 <= after_defense <= 100000000
            and type(vulnerability) is int and -10000 <= vulnerability <= 10000
            and type(fortified) is int and -10000 <= fortified <= 10000):
        n = after_defense * (100 + vulnerability)
        v = _round_positive_ratio(-n if n < 0 else n, 100)
        if n < 0:
            v = -v
        n = v * (100 - fortified)
        f = _round_positive_ratio(-n if n < 0 else n, 100)
        before_critical = -f if n < 0 else f
    else:
        after_vulnerability = engine.round_ratio(after_defense * (100 + vulnerability), 100)
        before_critical = engine.round_ratio(after_vulnerability * (100 - fortified), 100)
    if _standard_battle(battle):
        final_damage, critical = _critical_damage_typed(battle, actor, before_critical)
    else:
        final_damage, critical = _dispatch_extra__critical_damage(battle, actor.spec.unit_id, before_critical)
    remaining_damage = _absorb_shields_fast(battle, target, final_damage, action_id)
    if (target._core.hp_is_native and type(remaining_damage) is int
            and 0 <= remaining_damage <= 1152921504606846976):
        damage_native = remaining_damage
        applied_native = min(target._core.hp_native, damage_native)
        target._core.hp_native -= applied_native
        applied = applied_native
        knocked_out = target._core.hp_native == 0
    else:
        applied = min(target.current_hp, remaining_damage)
        target.current_hp = target.current_hp - applied
        knocked_out = target.current_hp == 0
    if knocked_out:
        if target.spec.side == "ally":
            target.downed = True
            knockout = "unit.knocked_out"
        else:
            target.removed = True
            knockout = "unit.removed"
    return final_damage, critical, remaining_damage, applied, knockout


cpdef object resolve_hit_fast(battle, attacker, defender, amount, damage_type, action_id):
    """Public entry point for the typed hit resolver."""
    if not isinstance(attacker, FastUnitState) or not isinstance(defender, FastUnitState):
        return NotImplemented
    return _resolve_hit_native(battle, <FastUnitState>attacker, <FastUnitState>defender,
                               amount, damage_type, action_id)

cdef bint _tick_compact_reflect(object battle, FastUnitState unit) except -1:
    cdef NativeEffectVector effects
    cdef NativeReflectState effect
    cdef NativeEventLog log
    cdef object item, log_obj
    cdef set seen = set()
    cdef Py_ssize_t i, count = 0
    if (not _standard_battle(battle) or not battle.minimal_events or not battle.compact_events
            or type(unit) is not FastUnitState or type(unit.reflect_effects) is not NativeEffectVector):
        return False
    log_obj = battle._event_log
    if type(log_obj) is not NativeEventLog:
        return False
    effects = <NativeEffectVector>unit.reflect_effects
    for i in range(effects._size):
        item = effects._at(i)
        if type(item) is not NativeReflectState:
            return False
        effect = <NativeReflectState>item
        if (type(effect.instance_id) is not str or effect.instance_id in seen
                or effect.remaining_turns <= -1152921504606846976):
            return False
        seen.add(effect.instance_id)
    i = 0
    while i < effects._size:
        effect = <NativeReflectState>effects._at(i)
        if effect.applied_turn == battle.turn_counter:
            i += 1
            continue
        effect.remaining_turns -= 1
        count += 1
        if effect.remaining_turns <= 0:
            effects._pop(i)
            count += 1
        else:
            i += 1
    if count:
        log = <NativeEventLog>log_obj
        for i in range(count):
            log._records._append(engine._OMITTED_EVENT)
        _add_battle_sequence(battle, count)
    return True


def tick_reflect_fast(battle, value):
    cdef FastUnitState target
    if not isinstance(value, FastUnitState):
        return False
    target = <FastUnitState>value
    if _tick_compact_reflect(battle, target):
        return True
    for effect in list(target.reflect_effects):
        if effect.applied_turn == battle.turn_counter:
            continue
        effect.remaining_turns -= 1
        _emit_native(battle, "status.ticked", "status.reflect", effect.source_id,
                   target.spec.unit_id, ["domain.status", "effect.buff", "effect.reflect"],
                   amount={"remaining": effect.remaining_turns},
                   effect_instance_id=effect.instance_id)
        if effect.remaining_turns <= 0:
            target.reflect_effects.remove(effect)
            _emit_native(battle, "status.expired", "status.reflect", effect.source_id,
                       target.spec.unit_id, ["domain.status", "effect.buff", "effect.reflect"],
                       amount={"reason": "duration_elapsed"},
                       effect_instance_id=effect.instance_id)
    return True


cdef bint _tick_compact_turn_buffs(object battle, FastUnitState unit, bint taunts) except -1:
    cdef NativeEffectVector effects
    cdef NativeTauntState taunt
    cdef NativeTimedCriticalBoostState boost
    cdef NativeEventLog log
    cdef object item, instance, source, log_obj
    cdef set seen = set()
    cdef Py_ssize_t i, count = 0
    cdef long long remaining
    if (not _standard_battle(battle) or not battle.minimal_events or not battle.compact_events
            or type(unit) is not FastUnitState or type(battle.units) is not NativeEffectMap):
        return False
    log_obj = battle._event_log
    if type(log_obj) is not NativeEventLog:
        return False
    if taunts:
        if type(unit.taunts) is not NativeEffectVector:
            return False
        effects = <NativeEffectVector>unit.taunts
    else:
        if type(unit.timed_critical_boosts) is not NativeEffectVector:
            return False
        effects = <NativeEffectVector>unit.timed_critical_boosts
    for i in range(effects._size):
        item = effects._at(i)
        if taunts:
            if type(item) is not NativeTauntState:
                return False
            taunt = <NativeTauntState>item
            instance = taunt.instance_id
            remaining = taunt.remaining_turns
            # Preserve the reference path's missing-source error behavior.
            if remaining > 1 and _map_get(battle.units, taunt.source_id) is None:
                return False
        else:
            if type(item) is not NativeTimedCriticalBoostState:
                return False
            boost = <NativeTimedCriticalBoostState>item
            instance = boost.instance_id
            remaining = boost.remaining_turns
        if type(instance) is not str or instance in seen or remaining <= -1152921504606846976:
            return False
        seen.add(instance)
    i = 0
    while i < effects._size:
        if taunts:
            taunt = <NativeTauntState>effects._at(i)
            taunt.remaining_turns -= 1
            if taunt.remaining_turns <= 0:
                effects._pop(i)
                count += 1
                continue
            source = _map_at(battle.units, taunt.source_id)
            if source.removed:
                effects._pop(i)
                count += 1
                continue
        else:
            boost = <NativeTimedCriticalBoostState>effects._at(i)
            if boost.applied_turn == battle.turn_counter:
                i += 1
                continue
            boost.remaining_turns -= 1
            if not boost.remaining_turns:
                effects._pop(i)
                count += 1
                continue
        i += 1
    if count:
        log = <NativeEventLog>log_obj
        for i in range(count):
            log._records._append(engine._OMITTED_EVENT)
        _add_battle_sequence(battle, count)
    return True


def tick_taunts_fast(battle, value):
    cdef FastUnitState target
    if not isinstance(value, FastUnitState):
        return False
    target = <FastUnitState>value
    if _tick_compact_turn_buffs(battle, target, True):
        return True
    for taunt in list(target.taunts):
        taunt.remaining_turns -= 1
        if taunt.remaining_turns <= 0 or _map_at(battle.units, taunt.source_id).removed:
            target.taunts.remove(taunt)
            _emit_native(battle, "status.expired", "status.taunt", taunt.source_id,
                       target.spec.unit_id, ["domain.status", "effect.debuff", "effect.taunt"],
                       amount={"reason": "duration_elapsed" if taunt.remaining_turns <= 0
                               else "source_unavailable"},
                       effect_instance_id=taunt.instance_id)
    return True


def tick_blood_pact_fast(battle, value):
    cdef FastUnitState unit
    if not isinstance(value, FastUnitState):
        return False
    unit = <FastUnitState>value
    for source, boost in list(unit.blood_pact_boosts.items()):
        if boost["applied_turn"] == battle.turn_counter:
            continue
        _decrement_effect(boost)
        if not boost["remaining_turns"]:
            del unit.blood_pact_boosts[source]
            _emit_native(battle, "status.expired", "logan.blood_pact.empowered", source,
                       unit.spec.unit_id, ["domain.status", "effect.buff", "effect.siphon"],
                       amount={"reason": "duration_elapsed", "percent": engine.CHARACTER_TUNING["logan"]["siphon"]},
                       effect_instance_id=boost["instance_id"])
    return True


cpdef object tick_bleed_fast(battle, value):
    cdef FastUnitState target
    if not isinstance(value, FastUnitState):
        return False
    target = <FastUnitState>value
    if not target.bleed_stacks:
        return True
    before = len(target.bleed_stacks)
    stack = target.bleed_stacks.pop(0)
    tick = _emit_native(battle, "status.ticked", "status.bleed", target.spec.unit_id, target.spec.unit_id,
                      ["domain.status", "effect.dot", "trigger.turn_start"],
                      amount={"remaining": before - 1, "percent": 2},
                      state_change={"field": "bleed_stacks", "before": before, "after": before - 1},
                      caused_by=[stack["instance_id"]])
    amount = engine.round_ratio(target.spec.stats.hp * 2, 100)
    lost = _dispatch_extra__fixed_hp_damage(battle, target, amount, stack["source_id"], "status.bleed", caused_by=[tick])
    source = battle.units.get(stack["source_id"])
    if source is not None:
        _dispatch_extra__siphon(battle, source, lost, tick)
    return True


def end_slow_fast(battle, value):
    cdef FastUnitState unit
    if not isinstance(value, FastUnitState):
        return False
    unit = <FastUnitState>value
    for effect in list(unit.slows):
        _decrement_effect(effect)
        _emit_native(battle, "status.ticked", effect["mechanic_id"], effect["source_id"],
                   unit.spec.unit_id, ["domain.status", "effect.debuff", "effect.slow"],
                   amount={"remaining": effect["remaining_turns"], "unit": "target_turns"})
        if effect["remaining_turns"] == 0:
            unit.slows.remove(effect)
            _emit_native(battle, "status.expired", effect["mechanic_id"], effect["source_id"],
                       unit.spec.unit_id, ["domain.status", "effect.debuff", "effect.slow"],
                       amount={"reason": "duration_elapsed"})
    return True


def tick_timed_attack_boosts_fast(battle, value):
    cdef FastUnitState unit
    if not isinstance(value, FastUnitState):
        return False
    unit = <FastUnitState>value
    for boost in list(unit.timed_attack_boosts):
        if boost.applied_turn == battle.turn_counter:
            continue
        boost.remaining_turns -= 1
        if boost.remaining_turns == 0:
            before = unit.effective_attack
            unit.timed_attack_boosts.remove(boost)
            _emit_native(battle, "status.expired", "tsunade.thrash.attack_boost", boost.source_id,
                       unit.spec.unit_id, ["domain.status", "effect.attack_boost"],
                       amount={"reason": "duration_elapsed"},
                       state_change={"field": "effective_attack", "before": before,
                                     "after": unit.effective_attack},
                       duration={"value": 2, "unit": "target_turns", "remaining": 0},
                       effect_instance_id=boost.instance_id)
    return True


def tick_critical_boosts_fast(battle, value):
    cdef FastUnitState unit
    if not isinstance(value, FastUnitState):
        return False
    unit = <FastUnitState>value
    if _tick_compact_turn_buffs(battle, unit, False):
        return True
    for boost in list(unit.timed_critical_boosts):
        if boost.applied_turn == battle.turn_counter:
            continue
        boost.remaining_turns -= 1
        if not boost.remaining_turns:
            unit.timed_critical_boosts.remove(boost)
            _emit_native(battle, "status.expired", "dylan.basic_attack.critical_boost",
                       unit.spec.unit_id, unit.spec.unit_id,
                       ["domain.status", "effect.buff", "stat.critical_chance"],
                       amount={"reason": "duration_elapsed"}, effect_instance_id=boost.instance_id)
    return True


cpdef object tick_lily_amplification_fast(battle, value):
    cdef FastUnitState unit
    if not isinstance(value, FastUnitState):
        return False
    unit = <FastUnitState>value
    if (_standard_battle(battle) and battle.minimal_events and battle.compact_events
            and type(battle._event_log) is NativeEventLog
            and unit._status.magical_amplification_turns != _STATUS_OTHER
            and unit._status.magical_amplification_turns > -1152921504606846976
            and unit._status.magical_amplification_applied_turn != _STATUS_OTHER):
        if (unit._status.magical_amplification_turns
                and unit._status.magical_amplification_applied_turn != battle.turn_counter):
            unit._status.magical_amplification_turns -= 1
            if not unit._status.magical_amplification_turns:
                _omit_native(battle)
                unit.magical_amplification_instance = None
        return True
    if (not unit.magical_amplification_turns
            or unit.magical_amplification_applied_turn == battle.turn_counter):
        return True
    unit.magical_amplification_turns -= 1
    if not unit.magical_amplification_turns:
        _emit_native(battle, "status.expired", "lily.primordial_energy.amplification",
                   unit.spec.unit_id, unit.spec.unit_id,
                   ["domain.status", "effect.buff", "effect.amplification"],
                   amount={"reason": "duration_elapsed"},
                   effect_instance_id=unit.magical_amplification_instance)
        unit.magical_amplification_instance = None
    return True


def tick_radiant_glow_fast(battle, value):
    cdef FastUnitState target
    if not isinstance(value, FastUnitState):
        return False
    target = <FastUnitState>value
    tuning = engine.CHARACTER_TUNING["aurora"]
    for source_id, glow in list(target.radiant_glow.items()):
        if not target.alive:
            break
        tick = _emit_native(battle, "status.ticked", "aurora.radiant_glow", source_id, target.spec.unit_id,
                          ["domain.status", "effect.dot", "trigger.turn_start"],
                          amount={"stacks": glow["stacks"], "percent_per_stack": tuning["glow_percent"]},
                          caused_by=[glow["instance_id"]])
        amount = engine.round_ratio(target.spec.stats.hp * tuning["glow_percent"] * glow["stacks"], 100)
        lost = _dispatch_extra__fixed_hp_damage(battle, target, amount, source_id, "aurora.radiant_glow", caused_by=[tick])
        source = _map_get(battle.units, source_id)
        if source is not None:
            _dispatch_extra__siphon(battle, source, lost, tick)
        if not target.alive:
            break
        _decrement_effect(glow)
        if glow["remaining_turns"] == 0:
            del target.radiant_glow[source_id]
            _emit_native(battle, "status.expired", "aurora.radiant_glow", source_id, target.spec.unit_id,
                       ["domain.status", "effect.dot"], amount={"reason": "duration_elapsed"},
                       caused_by=[tick], effect_instance_id=glow["instance_id"])
    return True


def tick_prismatic_field_fast(battle, value):
    cdef FastUnitState actor
    if not isinstance(value, FastUnitState):
        return False
    actor = <FastUnitState>value
    if (_standard_battle(battle) and battle.minimal_events and battle.compact_events
            and type(battle._event_log) is NativeEventLog
            and actor._status.prismatic_field_turns != _STATUS_OTHER
            and actor._status.prismatic_field_turns > -1152921504606846976
            and actor._status.prismatic_field_applied_turn != _STATUS_OTHER):
        if (actor._status.prismatic_field_turns
                and actor._status.prismatic_field_applied_turn != battle.turn_counter):
            actor._status.prismatic_field_turns -= 1
            if not actor._status.prismatic_field_turns:
                uid = actor.unit_id
                for ally_id in battle.formation[actor.side]:
                    _map_at(battle.units, ally_id).field_attack_bonuses.pop(uid, None)
                _omit_native(battle)
        return True
    if not actor.prismatic_field_turns or actor.prismatic_field_applied_turn == battle.turn_counter:
        return True
    actor.prismatic_field_turns -= 1
    if actor.prismatic_field_turns:
        return True
    uid = actor.spec.unit_id
    for ally_id in battle.formation[actor.spec.side]:
        _map_at(battle.units, ally_id).field_attack_bonuses.pop(uid, None)
    _emit_native(battle, "status.expired", "aurora.prismatic_field", uid, uid,
               ["domain.status", "effect.buff", "effect.attack_boost"],
               amount={"reason": "duration_elapsed"})
    return True


cpdef object end_blood_effects_fast(battle, value):
    """Advance active turn-end effects in the same order as the reference."""
    cdef FastUnitState unit
    if not isinstance(value, FastUnitState):
        return False
    unit = <FastUnitState>value
    if unit.desolated_prison_turns and unit.desolated_prison_applied_turn != battle.turn_counter:
        unit.desolated_prison_turns -= 1
        if not unit.desolated_prison_turns:
            _emit_native(battle, "status.expired", "shade.desolated_prison", unit.spec.unit_id, unit.spec.unit_id,
                         ["domain.status", "effect.buff"], amount={"reason": "duration_elapsed"})
    if unit.blood_pact_boosts:
        tick_blood_pact_fast(battle, unit)
    if unit.prismatic_field_turns:
        tick_prismatic_field_fast(battle, unit)
    if unit.magical_amplification_turns:
        tick_lily_amplification_fast(battle, unit)
    if unit.timed_attack_boosts:
        tick_timed_attack_boosts_fast(battle, unit)
    if unit.timed_critical_boosts:
        tick_critical_boosts_fast(battle, unit)
    if unit.taunts:
        tick_taunts_fast(battle, unit)
    if unit.reflect_effects:
        tick_reflect_fast(battle, unit)
    return True


cpdef object basic_fast(object battle, object actor, object target_id, object caused_by=None):
    cdef FastUnitState typed_unit
    if not isinstance(actor, FastUnitState):
        raise TypeError("Expected FastUnitState")
    typed_unit = <FastUnitState>actor
    if typed_unit._core.character_code == _CHAR_SHADE:
        _dispatch_extra__shade_basic(battle, typed_unit, caused_by=caused_by)
    elif typed_unit._core.character_code == _CHAR_SOUL:
        n = typed_unit.enhance_stacks
        targets = _dispatch_extra__soul_basic_targets(battle, target_id)
        quarters = engine.CHARACTER_TUNING["soul"]["basic_quarters"] * (1 + n)
        _dispatch_attack(battle, typed_unit, targets, "true", quarters,
                     mechanic_id="soul.basic_attack", distribution="full",
                     target_shape="single" if n < 3 else "blast" if n < 5 else "aoe")
        _dispatch_extra__consume_basic_buff(battle, typed_unit)
        if n:
            _emit_native(battle, "resource.changed", "soul.basic_attack", typed_unit.unit_id,
                       typed_unit.unit_id, ["domain.resource", "effect.buff"],
                       amount={"resource": "enhance_stacks", "spent": n},
                       state_change={"field": "enhance_stacks", "before": n, "after": 0})
        typed_unit.enhance_stacks = 0
        typed_unit.next_basic_amplification_percent = 0
        _dispatch_change_energy(battle, typed_unit, 10, "soul.basic_attack")
        _dispatch_change_sp(battle, 1, "soul.basic_attack", typed_unit.unit_id)
    elif typed_unit._core.character_code == _CHAR_AURORA:
        _dispatch_attack(battle, typed_unit, _dispatch_living_ids(battle, "enemy"), "true", engine.CHARACTER_TUNING["aurora"]["basic_quarters"],
                     mechanic_id="aurora.basic_attack", distribution="full", target_shape="aoe")
        _dispatch_extra__consume_basic_buff(battle, typed_unit)
        _dispatch_change_energy(battle, typed_unit, 10, "aurora.basic_attack")
        _dispatch_change_sp(battle, 1, "aurora.basic_attack", typed_unit.unit_id)
    elif typed_unit._core.character_code == _CHAR_ANGEL:
        targets = _dispatch_extra__selected_targets(battle, typed_unit, "enemy", target_id)
        action = _dispatch_attack(battle, typed_unit, targets, "magical", engine.CHARACTER_TUNING["angel"]["basic_quarters"],
                              mechanic_id="angel.basic_attack", distribution="full", target_shape="single")
        _dispatch_extra__consume_basic_buff(battle, typed_unit)
        if battle.units[targets[0]].alive:
            _dispatch_extra_apply_slow(battle, targets[0], engine.CHARACTER_TUNING["angel"]["slow"],
                            engine.CHARACTER_TUNING["angel"]["slow_turns"], typed_unit.unit_id,
                            "angel.basic_attack.slow", caused_by=[action])
        _dispatch_change_energy(battle, typed_unit, 10, "angel.basic_attack")
        _dispatch_change_sp(battle, 1, "angel.basic_attack", typed_unit.unit_id)
    elif typed_unit._core.character_code == _CHAR_DAWN:
        target_ids = _dispatch_extra__selected_targets(battle, typed_unit, "enemy", target_id)
        multiplier = engine.CHARACTER_TUNING["dawn"]["basic_quarters"]
        _dispatch_attack(battle, typed_unit, target_ids, "magical", multiplier,
                     mechanic_id="dawn.basic_attack", distribution="full",
                     target_shape="single")
        _dispatch_extra__consume_basic_buff(battle, typed_unit)
        _dispatch_change_energy(battle, typed_unit, engine.CHARACTER_TUNING["dawn"]["basic_energy"], "dawn.basic_attack")
        _dispatch_change_sp(battle, 1, "dawn.basic_attack", typed_unit.unit_id)
    elif typed_unit._core.character_code == _CHAR_DYLAN:
        targets = _dispatch_extra__blast_targets(battle, target_id)
        multiplier = engine.CHARACTER_TUNING["dylan"]["basic_quarters"]
        _dispatch_attack(battle, typed_unit, targets, "physical", multiplier,
                     mechanic_id="dylan.basic_attack", distribution="full",
                     target_shape="blast")
        _dispatch_extra__consume_basic_buff(battle, typed_unit)
        _dispatch_extra__dylan_critical_boost(battle, typed_unit)
        _dispatch_change_energy(battle, typed_unit, 10, "dylan.basic_attack")
        _dispatch_change_sp(battle, 1, "dylan.basic_attack", typed_unit.unit_id)
    elif typed_unit._core.character_code == _CHAR_LILY:
        _dispatch_attack(battle, typed_unit, _dispatch_living_ids(battle, "enemy"), "magical", engine.CHARACTER_TUNING["lily"]["basic_quarters"],
                     mechanic_id="lily.basic_attack", distribution="full", target_shape="aoe")
        _dispatch_extra__consume_basic_buff(battle, typed_unit)
        _dispatch_change_energy(battle, typed_unit, 10, "lily.basic_attack")
        _dispatch_change_sp(battle, 1, "lily.basic_attack", typed_unit.unit_id)
    elif typed_unit._core.character_code == _CHAR_TSUNADE:
        targets = _dispatch_extra__selected_targets(battle, typed_unit, "enemy", target_id)
        _dispatch_attack(battle, typed_unit, targets, "physical", engine.CHARACTER_TUNING["tsunade"]["basic_quarters"], mechanic_id="tsunade.basic_attack",
                     distribution="full", target_shape="single")
        _dispatch_extra__consume_basic_buff(battle, typed_unit)
        target = battle.units[targets[0]]
        if target.alive and not target.stunned_turns:
            success, event = _dispatch_extra__tsunade_roll(battle, typed_unit, "tsunade.basic_attack.stun", engine.CHARACTER_TUNING["tsunade"]["stun_chance"], targets[0])
            if success:
                _dispatch_extra_apply_stun(battle, targets[0], 1, typed_unit.unit_id, caused_by=[event])
        _dispatch_change_energy(battle, typed_unit, 10, "tsunade.basic_attack")
        _dispatch_change_sp(battle, 1, "tsunade.basic_attack", typed_unit.unit_id)
    elif typed_unit._core.character_code == _CHAR_LOGAN:
        targets = _dispatch_extra__blast_targets(battle, target_id)
        _dispatch_attack(battle, typed_unit, targets, "magical", engine.CHARACTER_TUNING["logan"]["basic_quarters"],
                     mechanic_id="logan.basic_attack", distribution="full",
                     target_shape="blast")
        _dispatch_extra__consume_basic_buff(battle, typed_unit)
        _dispatch_change_energy(battle, typed_unit, 10, "logan.basic_attack")
        _dispatch_change_sp(battle, 1, "logan.basic_attack", typed_unit.unit_id)
    elif typed_unit._core.character_code == _CHAR_LUNA:
        targets = _dispatch_living_ids(battle, "enemy")
        multiplier = engine.CHARACTER_TUNING["luna"]["basic_quarters"]
        _dispatch_attack(battle, typed_unit, targets, "mixed", multiplier,
                     mechanic_id="luna.basic_attack", distribution="distributed",
                     target_shape="aoe")
        _dispatch_extra__consume_basic_buff(battle, typed_unit)
        _dispatch_change_energy(battle, typed_unit, 10, "luna.basic_attack")
        _dispatch_change_sp(battle, 1, "luna.basic_attack", typed_unit.unit_id)
    else:
        target_ids = _dispatch_extra__selected_targets(battle, typed_unit, _dispatch_extra__opposing_side(battle, typed_unit), target_id)
        multiplier = typed_unit.spec.basic_multiplier_quarters
        _dispatch_attack(battle, typed_unit, target_ids, typed_unit.spec.basic_damage_type,
                     multiplier,
                     mechanic_id=f"{typed_unit.character}.basic_attack",
                     distribution="full", target_shape="single")
        _dispatch_extra__consume_basic_buff(battle, typed_unit)
        _dispatch_change_energy(battle, typed_unit, 10, f"{typed_unit.character}.basic_attack")
        if typed_unit.side == "ally":
            _dispatch_change_sp(battle, 1, f"{typed_unit.character}.basic_attack", typed_unit.unit_id)


def arcane_acid_fast(battle, actor):
    cdef FastUnitState typed_unit
    if not isinstance(actor, FastUnitState):
        raise TypeError("Expected FastUnitState")
    typed_unit = <FastUnitState>actor
    if battle.skill_points < 1:
        raise ValueError("Not enough Skill Points")
    targets = _dispatch_living_ids(battle, "enemy")
    if not targets:
        raise ValueError("Arcane Acid requires a living enemy")
    _dispatch_change_sp(battle, -1, "lily.arcane_acid", typed_unit.unit_id)
    action = _dispatch_attack(battle, typed_unit, targets, "magical", engine.CHARACTER_TUNING["lily"]["skill_quarters"], mechanic_id="lily.arcane_acid",
                          distribution="full", target_shape="aoe")
    for uid in targets:
        if _map_at(battle.units, uid).alive:
            _dispatch_extra_apply_shred(battle, uid, engine.CHARACTER_TUNING["lily"]["shred"], 2, typed_unit.unit_id, kind="magical",
                             mechanic_id="lily.arcane_acid.shred", caused_by=[action])
    _dispatch_change_energy(battle, typed_unit, 20, "lily.arcane_acid")


def body_slam_fast(battle, actor, target_id):
    cdef FastUnitState typed_unit
    if not isinstance(actor, FastUnitState):
        raise TypeError("Expected FastUnitState")
    typed_unit = <FastUnitState>actor
    if battle.skill_points < 1:
        raise ValueError("Not enough Skill Points")
    targets = _dispatch_extra__blast_targets(battle, target_id)
    _dispatch_change_sp(battle, -1, "tsunade.body_slam", typed_unit.unit_id)
    attack = _dispatch_attack(battle, typed_unit, targets, "physical", engine.CHARACTER_TUNING["tsunade"]["skill_quarters"], mechanic_id="tsunade.body_slam",
                          distribution="full", target_shape="blast")
    success, event = _dispatch_extra__tsunade_roll(battle, typed_unit, "tsunade.body_slam.shred", engine.CHARACTER_TUNING["tsunade"]["shred_chance"])
    if success:
        for uid in targets:
            target = _map_at(battle.units, uid)
            stacks = [e for e in target.shred_effects if e.source_id == typed_unit.unit_id
                      and e.stack_group == "tsunade.body_slam.shred"]
            if target.alive and len(stacks) >= 2:
                for stack in stacks:
                    before = stack.remaining_turns
                    stack.remaining_turns = 2
                    _emit_native(battle, "status.refreshed", "tsunade.body_slam.shred", typed_unit.unit_id, uid,
                               ["domain.status", "effect.debuff", "effect.shred", "effect.physical_shred"],
                               amount={"shred_kind": "physical", "shred_percent": engine.CHARACTER_TUNING["tsunade"]["shred"], "maximum_stacks": 2},
                               state_change={"field": "shred_duration", "before": before, "after": 2},
                               duration={"value": 2, "unit": "target_turns", "tick_at": "turn_start", "remaining": 2},
                               caused_by=[attack, event], effect_instance_id=stack.instance_id)
            elif target.alive:
                _dispatch_extra_apply_shred(battle, uid, engine.CHARACTER_TUNING["tsunade"]["shred"], 2, typed_unit.unit_id, kind="physical",
                                 mechanic_id="tsunade.body_slam.shred", caused_by=[attack, event],
                                 stack_group="tsunade.body_slam.shred")
    _dispatch_change_energy(battle, typed_unit, 20, "tsunade.body_slam")


def shade_basic_fast(battle, actor, caused_by=None):
    cdef FastUnitState typed_unit
    if not isinstance(actor, FastUnitState):
        raise TypeError("Expected FastUnitState")
    typed_unit = <FastUnitState>actor
    targets = _dispatch_living_ids(battle, "enemy")
    if not targets:
        return
    tuning = engine.CHARACTER_TUNING["shade"]
    action = _dispatch_attack(battle, typed_unit, targets, "mixed", tuning["basic_quarters"],
                          mechanic_id="shade.basic_attack", distribution="full",
                          target_shape="aoe", caused_by=caused_by)
    chance = _dispatch_extra__proc_chance(battle, typed_unit, tuning["delay_chance"])
    roll, success = _roll_percent(battle.mechanic_rng, chance)
    event = _emit_native(battle, "chance.rolled", "shade.shadow_cast.delay", typed_unit.unit_id, None,
                       ["domain.random"], amount={"chance_percent": chance, "roll": roll,
                       "success": success}, caused_by=[action])
    if success:
        for uid in targets:
            target = _map_at(battle.units, uid)
            if not target.alive:
                continue
            before = target.action_progress
            _shift_progress_ratio(target, -tuning["delay"], 100)
            _emit_native(battle, "turn.progress_changed", "shade.basic_attack.delay", typed_unit.unit_id, uid,
                       ["domain.turn_order", "effect.action_delay"],
                       amount={"action_delay_percent": tuning["delay"]},
                       state_change={"field": "action_progress", "before": str(before),
                                     "after": str(target.action_progress)}, caused_by=[event])
    _dispatch_extra__consume_basic_buff(battle, typed_unit)
    _dispatch_change_energy(battle, typed_unit, 10, "shade.basic_attack")
    _dispatch_change_sp(battle, 1, "shade.basic_attack", typed_unit.unit_id)


def shade_eclipse_fast(battle, actor):
    cdef FastUnitState typed_unit
    if not isinstance(actor, FastUnitState):
        raise TypeError("Expected FastUnitState")
    typed_unit = <FastUnitState>actor
    cost = 0 if typed_unit.desolated_prison_turns else 1
    if battle.skill_points < cost:
        raise ValueError("Eclipse requires one Skill Point outside Desolated Prison")
    tuning = engine.CHARACTER_TUNING["shade"]
    action = _emit_native(battle, "action.resolved", "shade.eclipse", typed_unit.unit_id, None,
                        ["trigger.action", "effect.heal"], amount={"outcome": "applied"})
    if cost:
        _dispatch_change_sp(battle, -cost, "shade.eclipse", typed_unit.unit_id)
    healing = engine.round_ratio(typed_unit.base_hp * tuning["heal"], 100)
    for uid in _dispatch_living_ids(battle, "ally"):
        _dispatch_extra_heal_flat(battle, uid, healing, typed_unit.unit_id, "shade.eclipse", caused_by=[action])
        _dispatch_change_energy(battle, _map_at(battle.units, uid), tuning["party_energy"], "shade.eclipse",
                            typed_unit.unit_id, caused_by=[action])
    _dispatch_change_energy(battle, typed_unit, tuning["skill_energy"], "shade.eclipse", caused_by=[action])


def trigger_shade_desolated_prison_fast(battle, actor, cause):
    cdef FastUnitState typed_unit
    if not isinstance(actor, FastUnitState):
        raise TypeError("Expected FastUnitState")
    typed_unit = <FastUnitState>actor
    if typed_unit.side != "ally" or typed_unit._core.character_code == _CHAR_SHADE:
        return
    for uid in battle.formation["ally"]:
        shade = _map_at(battle.units, uid)
        if (shade.spec.character != "shade" or not shade.alive or shade.stunned_turns
                or not shade.desolated_prison_turns or uid == typed_unit.unit_id):
            continue
        if shade.desolated_prison_trigger_turn != battle.turn_counter:
            shade.desolated_prison_trigger_turn = battle.turn_counter
            shade.desolated_prison_sources.clear()
        if typed_unit.unit_id in shade.desolated_prison_sources:
            continue
        shade.desolated_prison_sources.add(typed_unit.unit_id)
        _dispatch_basic(battle, shade, None, caused_by=[cause])


cpdef object first_strike_fast(battle, actor, target_id):
    cdef FastUnitState typed_unit
    if not isinstance(actor, FastUnitState):
        raise TypeError("Expected FastUnitState")
    typed_unit = <FastUnitState>actor
    if battle.skill_points < 1:
        raise ValueError("Not enough Skill Points")
    if target_id not in _dispatch_living_ids(battle, "enemy"):
        raise ValueError("First Strike requires a living enemy target")
    target = _map_at(battle.units, target_id)
    multiplier_quarters = engine.CHARACTER_TUNING["dylan"]["first_strike_marked_quarters" if target.marks.get("lethality", 0) else "first_strike_unmarked_quarters"]
    _dispatch_change_sp(battle, -1, "dylan.first_strike", typed_unit.unit_id)
    _dispatch_attack(battle, typed_unit, [target_id], "physical", multiplier_quarters,
                 mechanic_id="dylan.first_strike", distribution="full",
                 target_shape="single")
    _dispatch_change_energy(battle, typed_unit, 20, "dylan.first_strike")


def luna_exposed_fast(battle, actor):
    cdef FastUnitState typed_unit
    if not isinstance(actor, FastUnitState):
        raise TypeError("Expected FastUnitState")
    typed_unit = <FastUnitState>actor
    if battle.skill_points < 1:
        raise ValueError("Not enough Skill Points")
    targets = _dispatch_living_ids(battle, "enemy")
    if not targets:
        raise ValueError("Exposed requires at least one living enemy")
    _dispatch_change_sp(battle, -1, "luna.exposed", typed_unit.unit_id)
    action_id = _dispatch_attack(battle, typed_unit, targets, "mixed", engine.CHARACTER_TUNING["luna"]["skill_quarters"],
                             mechanic_id="luna.exposed", distribution="distributed",
                             target_shape="aoe")
    for target_id in targets:
        target = _map_at(battle.units, target_id)
        if not target.alive:
            continue
        if len(target.exposed_stacks) < engine.LUNA_EXPOSED_MAX_STACKS:
            before_stacks = len(target.exposed_stacks)
            mark_instance_id = f"evt_{battle.sequence + 1:05d}"
            mark_instance_id = _emit_native(battle,
                "status.applied", "luna.exposed", typed_unit.unit_id, target_id,
                ["domain.status", "effect.mark", "target.enemy"],
                amount={"mark": "exposed", "stack": before_stacks + 1,
                        "maximum_stacks": engine.LUNA_EXPOSED_MAX_STACKS},
                state_change={"field": "mark_stacks.exposed",
                              "before": before_stacks,
                              "after": before_stacks + 1},
                caused_by=[action_id],
                duration={"value": engine.LUNA_EXPOSED_DURATION, "unit": "target_turns",
                          "tick_at": "turn_start", "remaining": engine.LUNA_EXPOSED_DURATION},
                effect_instance_id=mark_instance_id)
            vulnerability_instance_id = _dispatch_extra_apply_vulnerability(battle,
                target_id, engine.LUNA_EXPOSED_VULNERABILITY_PERCENT, engine.LUNA_EXPOSED_DURATION, typed_unit.unit_id,
                caused_by=[mark_instance_id], mechanic_id="luna.exposed_vulnerability")
            target.exposed_stacks.append(_new_effect("ExposedStackState",
                remaining_turns=engine.LUNA_EXPOSED_DURATION, mark_instance_id=mark_instance_id,
                vulnerability_instance_id=vulnerability_instance_id))
        else:
            for stack in target.exposed_stacks:
                before = stack.remaining_turns
                vulnerability_effect = next(
                    effect for effect in target.vulnerability_effects
                    if effect.instance_id == stack.vulnerability_instance_id)
                before_vulnerability_duration = vulnerability_effect.remaining_turns
                stack.remaining_turns = engine.LUNA_EXPOSED_DURATION
                vulnerability_effect.remaining_turns = engine.LUNA_EXPOSED_DURATION
                _emit_native(battle, "status.refreshed", "luna.exposed", typed_unit.unit_id,
                           target_id, ["domain.status", "effect.mark"],
                           amount={"mark": "exposed", "remaining": engine.LUNA_EXPOSED_DURATION,
                                   "unit": "target_turns"},
                           state_change={"field": "mark_duration",
                                         "before": before, "after": engine.LUNA_EXPOSED_DURATION},
                           caused_by=[action_id],
                           duration={"value": engine.LUNA_EXPOSED_DURATION, "unit": "target_turns",
                                     "tick_at": "turn_start", "remaining": engine.LUNA_EXPOSED_DURATION},
                           effect_instance_id=stack.mark_instance_id)
                _emit_native(battle, "status.refreshed", "status.vulnerability",
                           typed_unit.unit_id, target_id,
                           ["domain.status", "effect.debuff"],
                           amount={"vulnerability_percent": vulnerability_effect.percent,
                                   "remaining": engine.LUNA_EXPOSED_DURATION,
                                   "unit": "target_turns"},
                           state_change={"field": "vulnerability_duration",
                                         "before": before_vulnerability_duration,
                                         "after": engine.LUNA_EXPOSED_DURATION},
                           caused_by=[action_id],
                           duration={"value": engine.LUNA_EXPOSED_DURATION, "unit": "target_turns",
                                     "tick_at": "turn_start", "remaining": engine.LUNA_EXPOSED_DURATION},
                           effect_instance_id=stack.vulnerability_instance_id)
    _dispatch_change_energy(battle, typed_unit, 20, "luna.exposed")


cpdef object consume_basic_buff_fast(battle, FastUnitState actor):
    cdef FastUnitState typed_unit
    if not isinstance(actor, FastUnitState):
        raise TypeError("Expected FastUnitState")
    typed_unit = <FastUnitState>actor
    if typed_unit.basic_amplification_sources:
        before = typed_unit.next_basic_amplification_percent
        sources = list(typed_unit.basic_amplification_sources)
        typed_unit.next_basic_amplification_percent = 0
        typed_unit.basic_amplification_sources.clear()
        _emit_native(battle, "status.removed", "system.basic_amplification", typed_unit.unit_id,
                   typed_unit.unit_id, ["domain.status", "effect.buff", "effect.amplification"],
                   amount={"reason": "next_basic_attack_used"},
                   state_change={"field": "next_basic_amplification_percent", "before": before,
                                 "after": 0},
                   caused_by=[source["instance_id"] for source in sources])


cpdef object enhance_fast(battle, FastUnitState actor):
    cdef FastUnitState typed_unit
    if not isinstance(actor, FastUnitState):
        raise TypeError("Expected FastUnitState")
    typed_unit = <FastUnitState>actor
    if typed_unit.enhance_stacks >= 5:
        raise ValueError("Soul can have at most five Enhance stacks")
    if battle.skill_points < 1:
        raise ValueError("Not enough Skill Points")
    action_id = _emit_native(battle, "action.resolved", "soul.enhance", typed_unit.unit_id,
                            typed_unit.unit_id, ["domain.resource", "effect.buff", "trigger.action"],
                            amount={"outcome": "applied"})
    _dispatch_change_sp(battle, -1, "soul.enhance", typed_unit.unit_id)
    typed_unit.enhance_stacks += 1
    _emit_native(battle, "resource.changed", "soul.enhance", typed_unit.unit_id,
               typed_unit.unit_id, ["domain.resource", "effect.buff"],
               amount={"resource": "enhance_stacks", "gained": 1},
               state_change={"enhance_stacks": typed_unit.enhance_stacks},
               caused_by=[action_id])
    _dispatch_change_energy(battle, typed_unit, 20, "soul.enhance", caused_by=[action_id])


cpdef object sponsor_fast(battle, FastUnitState actor, target_id):
    cdef FastUnitState typed_unit
    if not isinstance(actor, FastUnitState):
        raise TypeError("Expected FastUnitState")
    typed_unit = <FastUnitState>actor
    if battle.skill_points < 1:
        raise ValueError("Not enough Skill Points")
    target = _map_at(battle.units, target_id)
    if target.spec.side != typed_unit.side or not target.alive or target is typed_unit:
        raise ValueError("Sponsor must target another living ally")
    _dispatch_change_sp(battle, -1, "dawn.sponsor", typed_unit.unit_id)
    action_id = _emit_native(battle, "action.resolved", "dawn.sponsor", typed_unit.unit_id,
                           target_id, ["domain.status", "effect.buff", "trigger.action"],
                           amount={"outcome": "applied"})
    _dispatch_extra_apply_basic_amplification(battle, target_id, engine.CHARACTER_TUNING["dawn"]["sponsor"], typed_unit.unit_id,
                                   mechanic_id="dawn.sponsor", caused_by=[action_id])
    _dispatch_change_energy(battle, typed_unit, engine.CHARACTER_TUNING["dawn"]["sponsor_energy"], "dawn.sponsor")
    _dispatch_change_sp(battle, 1, "dawn.sponsor", typed_unit.unit_id)


cpdef object tidal_wave_fast(battle, FastUnitState actor, target_id):
    cdef FastUnitState typed_unit
    if not isinstance(actor, FastUnitState):
        raise TypeError("Expected FastUnitState")
    typed_unit = <FastUnitState>actor
    if battle.skill_points < 1:
        raise ValueError("Tidal Wave requires 1 Skill Point")
    tuning = engine.CHARACTER_TUNING["angel"]
    mode = typed_unit.tidal_wave_mode
    if mode == 0:
        targets, shape, multiplier = _dispatch_living_ids(battle, "enemy"), "aoe", tuning["tidal_aoe_quarters"]
    elif mode == 1:
        targets, shape, multiplier = _dispatch_extra__blast_targets(battle, target_id), "blast", tuning["tidal_blast_quarters"]
    else:
        targets, shape, multiplier = _dispatch_extra__selected_targets(battle, typed_unit, "enemy", target_id), "single", tuning["tidal_single_quarters"]
    if not targets:
        raise ValueError("Tidal Wave requires a living enemy")
    _dispatch_change_sp(battle, -1, "angel.tidal_wave", typed_unit.unit_id)
    _dispatch_attack(battle, typed_unit, targets, "magical", multiplier, mechanic_id="angel.tidal_wave",
                 distribution="full", target_shape=shape)
    typed_unit.tidal_wave_mode = (mode + 1) % 3
    _emit_native(battle, "status.changed", "angel.tidal_wave.mode", typed_unit.unit_id, typed_unit.unit_id,
               ["domain.status"], state_change={"field": "tidal_wave_mode",
                                               "before": mode + 1, "after": typed_unit.tidal_wave_mode + 1})
    _dispatch_change_energy(battle, typed_unit, 20, "angel.tidal_wave")


def radiant_glow_fast(battle, actor):
    cdef FastUnitState typed_unit
    if not isinstance(actor, FastUnitState):
        raise TypeError("Expected FastUnitState")
    typed_unit = <FastUnitState>actor
    targets = _dispatch_living_ids(battle, "enemy")
    if not targets:
        raise ValueError("Radiant Glow requires a living enemy")
    tuning = engine.CHARACTER_TUNING["aurora"]
    uid = typed_unit.unit_id
    if typed_unit.cosmic_veil_stacks:
        before = typed_unit.cosmic_veil_stacks
        typed_unit.cosmic_veil_stacks -= 1
        _emit_native(battle, "resource.changed", "aurora.cosmic_veil", uid, uid,
                   ["domain.resource", "action.skill"],
                   amount={"resource": "cosmic_veil_stacks", "spent": 1},
                   state_change={"field": "cosmic_veil_stacks", "before": before,
                                 "after": typed_unit.cosmic_veil_stacks})
    elif battle.skill_points >= 1:
        _dispatch_change_sp(battle, -1, "aurora.radiant_glow", uid)
    else:
        raise ValueError("Radiant Glow requires a Skill Point or Cosmic Veil")
    action = _emit_native(battle, "action.resolved", "aurora.radiant_glow", uid, None,
                        ["trigger.action", "action.skill", "effect.dot", "target.aoe"],
                        amount={"outcome": "applied"})
    for target_id in targets:
        target = _map_at(battle.units, target_id)
        previous = target.radiant_glow.get(uid)
        before = previous["stacks"] if previous else 0
        stacks = min(tuning["glow_max"], before + 1)
        instance = _emit_native(battle, "status.refreshed" if previous else "status.applied",
                              "aurora.radiant_glow", uid, target_id,
                              ["domain.status", "effect.dot", "target.enemy"],
                              amount={"stacks": stacks, "percent_per_stack": tuning["glow_percent"]},
                              state_change={"field": "radiant_glow_stacks", "before": before, "after": stacks},
                              duration={"value": tuning["glow_turns"], "unit": "target_turns",
                                        "tick_at": "turn_start", "remaining": tuning["glow_turns"]},
                              caused_by=[action])
        target.radiant_glow[uid] = _glow_record(stacks, tuning["glow_turns"], instance)
    _dispatch_change_energy(battle, typed_unit, 20, "aurora.radiant_glow")


def transfer_radiant_glow_fast(battle, target):
    cdef FastUnitState typed_unit
    if not isinstance(target, FastUnitState):
        raise TypeError("Expected FastUnitState")
    typed_unit = <FastUnitState>target
    if not typed_unit.radiant_glow:
        return
    formation = battle.formation[typed_unit.side]
    index = formation.index(typed_unit.unit_id)
    next_id = next((formation[(index + offset) % len(formation)]
                    for offset in range(1, len(formation))
                    if battle.units[formation[(index + offset) % len(formation)]].alive), None)
    effects = list(typed_unit.radiant_glow.items())
    typed_unit.radiant_glow.clear()
    if next_id is None:
        return
    recipient = _map_at(battle.units, next_id)
    for source_id, glow in effects:
        transferred = engine.round_ratio(glow["stacks"], 2)
        existing = recipient.radiant_glow.get(source_id)
        stacks = min(engine.CHARACTER_TUNING["aurora"]["glow_max"],
                     transferred + (existing["stacks"] if existing else 0))
        remaining = max(glow["remaining_turns"], existing["remaining_turns"] if existing else 0)
        instance = _emit_native(battle, "status.transferred", "aurora.radiant_glow", source_id, next_id,
                              ["domain.status", "effect.dot", "trigger.reaction"],
                              amount={"from": typed_unit.unit_id, "transferred_stacks": transferred,
                                      "stacks": stacks, "remaining_turns": remaining},
                              caused_by=[glow["instance_id"]])
        recipient.radiant_glow[source_id] = _glow_record(stacks, remaining, instance)


def prismatic_field_fast(battle, actor):
    cdef FastUnitState typed_unit
    if not isinstance(actor, FastUnitState):
        raise TypeError("Expected FastUnitState")
    typed_unit = <FastUnitState>actor
    tuning = engine.CHARACTER_TUNING["aurora"]
    uid = typed_unit.unit_id
    _dispatch_change_energy(battle, typed_unit, -typed_unit.spec.ultimate_cost, "aurora.prismatic_field")
    before = typed_unit.cosmic_veil_stacks
    typed_unit.cosmic_veil_stacks = tuning["veil_stacks"]
    _emit_native(battle, "resource.changed", "aurora.cosmic_veil", uid, uid, ["domain.resource"],
               amount={"resource": "cosmic_veil_stacks"},
               state_change={"field": "cosmic_veil_stacks", "before": before,
                             "after": typed_unit.cosmic_veil_stacks})
    typed_unit.prismatic_field_turns = tuning["field_turns"]
    typed_unit.prismatic_field_applied_turn = battle.turn_counter if battle.active_actor_id == uid else -1
    for ally_id in battle.formation[typed_unit.side]:
        _map_at(battle.units, ally_id).field_attack_bonuses[uid] = tuning["field_attack"]
    action = _emit_native(battle, "action.resolved", "aurora.prismatic_field", uid, None,
                        ["trigger.action", "action.ultimate"], amount={"outcome": "applied"})
    event = _emit_native(battle, "status.applied", "aurora.prismatic_field", uid, uid,
                       ["domain.status", "action.ultimate", "effect.buff", "effect.attack_boost", "target.team"],
                       amount={"attack_percent": tuning["field_attack"]},
                       duration={"value": tuning["field_turns"], "unit": "source_turns",
                                 "tick_at": "turn_end", "remaining": tuning["field_turns"]},
                       caused_by=[action])
    _dispatch_extra__aurora_advance(battle, typed_unit, event, "ultimate")


cpdef object aurora_advance_fast(battle, actor, cause, reason):
    cdef FastUnitState typed_unit
    if not isinstance(actor, FastUnitState):
        raise TypeError("Expected FastUnitState")
    typed_unit = <FastUnitState>actor
    if not typed_unit.alive:
        return
    percent = engine.CHARACTER_TUNING["aurora"]["advance"]
    before = typed_unit.action_progress
    _shift_progress_ratio(typed_unit, percent, 100)
    uid = typed_unit.unit_id
    _emit_native(battle, "turn.progress_changed", "aurora.prismatic_field", uid, uid,
               ["domain.turn_order", "effect.action_advance", "target.self"],
               amount={"action_advance_percent": percent, "reason": reason},
               state_change={"field": "action_progress", "before": str(before),
                             "after": str(typed_unit.action_progress)}, caused_by=[cause])
    if before < 1 <= typed_unit.action_progress:
        _emit_native(battle, "turn.ready", "aurora.prismatic_field", uid, uid,
                   ["domain.turn_order", "trigger.action_advance"],
                   amount={"action_progress": str(typed_unit.action_progress)}, caused_by=[cause])


def trigger_prismatic_field_fast(battle, attacker, cause):
    cdef FastUnitState typed_unit
    if not isinstance(attacker, FastUnitState):
        raise TypeError("Expected FastUnitState")
    typed_unit = <FastUnitState>attacker
    if not typed_unit.alive:
        return
    for uid in battle.formation[typed_unit.side]:
        source = _map_at(battle.units, uid)
        if uid != typed_unit.unit_id and source.alive and source.prismatic_field_turns:
            _dispatch_extra__aurora_advance(battle, source, cause, "ally_attack")


def monsoon_spring_fast(battle, actor):
    cdef FastUnitState typed_unit
    if not isinstance(actor, FastUnitState):
        raise TypeError("Expected FastUnitState")
    typed_unit = <FastUnitState>actor
    targets = [uid for uid in _dispatch_living_ids(battle, "ally") if uid != typed_unit.unit_id]
    tuning = engine.CHARACTER_TUNING["angel"]
    _dispatch_change_energy(battle, typed_unit, -typed_unit.spec.ultimate_cost, "angel.monsoon_spring")
    before = typed_unit._get_hp()
    drained = min(max(0, before - 1), engine.round_ratio(before * tuning["drain"], 100))
    typed_unit.current_hp -= drained
    event = _emit_native(battle, "health.drain", "angel.monsoon_spring", typed_unit.unit_id, typed_unit.unit_id,
                       ["domain.health", "effect.drain", "effect.toll"],
                       amount={"applied": drained, "unit": "HP"},
                       state_change={"field": "current_hp", "before": before, "after": typed_unit._get_hp()})
    for uid in targets:
        _dispatch_extra_heal_flat(battle, uid, drained, typed_unit.unit_id, "angel.monsoon_spring", caused_by=[event])
    previous = typed_unit.empowered_hydration_turns
    typed_unit.empowered_hydration_turns = tuning["hydration_turns"]
    _emit_native(battle, "status.applied", "angel.hydration.empowered", typed_unit.unit_id, typed_unit.unit_id,
               ["domain.status", "effect.buff", "effect.heal"],
               amount={"percent": tuning["empowered_hydration"], "remaining": typed_unit.empowered_hydration_turns},
               state_change={"field": "empowered_hydration_turns", "before": previous,
                             "after": typed_unit.empowered_hydration_turns}, caused_by=[event])


def blood_shield_fast(battle, actor):
    cdef FastUnitState typed_unit
    if not isinstance(actor, FastUnitState):
        raise TypeError("Expected FastUnitState")
    typed_unit = <FastUnitState>actor
    if battle.skill_points < 1 or not _dispatch_extra__can_blood_shield(battle, typed_unit):
        raise ValueError("Blood Shield requires 1 SP and enough HP to survive Drain")
    cost = engine.round_ratio(typed_unit.base_hp, 5)
    activation = _emit_native(battle, "action.resolved", "logan.blood_shield", typed_unit.unit_id,
                            None, ["trigger.action", "target.allies", "effect.shield"],
                            amount={"outcome": "activated", "hp_cost": cost})
    _dispatch_change_sp(battle, -1, "logan.blood_shield", typed_unit.unit_id)
    before = typed_unit._get_hp()
    typed_unit.current_hp -= cost
    drain = _emit_native(battle, "health.drain", "logan.blood_shield", typed_unit.unit_id,
                       typed_unit.unit_id, ["domain.health", "effect.toll", "effect.drain"],
                       amount={"percent": 20, "maximum_hp": typed_unit.base_hp,
                               "paid": cost, "unit": "HP"},
                       state_change={"field": "current_hp", "before": before,
                                     "after": typed_unit._get_hp()}, caused_by=[activation])
    if "logan.blood_shield.protection" not in typed_unit.spec.disabled_mechanics:
        for uid in _dispatch_living_ids(battle, "ally"):
            _dispatch_extra_grant_shield(battle, uid, cost, typed_unit.unit_id, caused_by=[drain])


cpdef object ultimate_fast(battle, actor, target_id):
    cdef FastUnitState typed_unit
    if not isinstance(actor, FastUnitState):
        raise TypeError("Expected FastUnitState")
    typed_unit = <FastUnitState>actor
    if not typed_unit.alive or typed_unit.stunned_turns:
        raise ValueError("A downed or stunned unit cannot use an Ultimate")
    if typed_unit._get_energy() < typed_unit.spec.ultimate_cost:
        raise ValueError("Not enough Ultimate energy")
    if typed_unit._core.character_code == _CHAR_SHADE:
        _dispatch_change_energy(battle, typed_unit, -typed_unit.spec.ultimate_cost, "shade.desolated_prison")
        typed_unit.desolated_prison_turns = engine.CHARACTER_TUNING["shade"]["desolated_prison_turns"]
        typed_unit.desolated_prison_applied_turn = battle.turn_counter if battle.active_actor_id == typed_unit.unit_id else -1
        _emit_native(battle, "status.applied", "shade.desolated_prison", typed_unit.unit_id, typed_unit.unit_id,
                   ["domain.status", "effect.buff", "action.ultimate"],
                   amount={"turns": typed_unit.desolated_prison_turns},
                   duration={"value": typed_unit.desolated_prison_turns, "unit": "target_turns",
                             "tick_at": "turn_end", "remaining": typed_unit.desolated_prison_turns})
    elif typed_unit._core.character_code == _CHAR_SOUL and typed_unit._get_energy() >= typed_unit.spec.ultimate_cost:
        targets = _dispatch_living_ids(battle, "enemy")
        if not targets:
            raise ValueError("Lethal Slash requires at least one living enemy")
        _dispatch_change_energy(battle, typed_unit, -typed_unit.spec.ultimate_cost, "soul.lethal_slash")
        action_id = _dispatch_attack(battle, typed_unit, targets, "true", engine.CHARACTER_TUNING["soul"]["ultimate_quarters"],
                     mechanic_id="soul.lethal_slash", distribution="full",
                     trigger_follow_up=False, target_shape="aoe", caused_by=None)
        before = typed_unit.follow_up_charges
        typed_unit.follow_up_charges = 5
        _emit_native(battle, "resource.changed", "soul.lethal_slash", typed_unit.unit_id,
                   typed_unit.unit_id, ["domain.resource", "trigger.reaction"],
                   amount={"resource": "follow_up_charges", "set_to": 5},
                   state_change={"field": "follow_up_charges", "before": before, "after": 5},
                   caused_by=[action_id])
    elif typed_unit._core.character_code == _CHAR_DAWN:
        if (target_id is None or target_id == typed_unit.unit_id or target_id not in battle.units
                or _map_at(battle.units, target_id).spec.side != typed_unit.side or not _map_at(battle.units, target_id).alive):
            raise ValueError("Investment requires another living ally target")
        _dispatch_change_energy(battle, typed_unit, -typed_unit.spec.ultimate_cost, "dawn.investment_ultimate")
        if "dawn.investment_ultimate" in typed_unit.spec.disabled_mechanics:
            _emit_native(battle, "action.resolved", "dawn.investment_ultimate",
                       typed_unit.unit_id, target_id, ["trigger.action"],
                       amount={"outcome": "benchmark_suppressed"})
            return
        advance = "dawn.investment_ultimate.advance" not in typed_unit.spec.disabled_mechanics
        restore = "dawn.investment_ultimate.sp" not in typed_unit.spec.disabled_mechanics
        energy = advance and "dawn.investment_ultimate.energy" not in typed_unit.spec.disabled_mechanics
        target = _map_at(battle.units, target_id)
        action_id = _emit_native(battle, "action.resolved", "dawn.investment_ultimate",
                               typed_unit.unit_id, target_id,
                               ["trigger.action", "effect.action_advance", "effect.buff"],
                               amount={"outcome": "applied", "action_advance_percent": 100 if advance else 0,
                                       "skill_points_restored": engine.CHARACTER_TUNING["dawn"]["investment_sp"] if restore else 0,
                                       "target_energy": engine.CHARACTER_TUNING["dawn"]["investment_energy"] if energy else 0})
        if advance:
            before = target.action_progress
            _shift_progress_ratio(target, 1, 1)
            _emit_native(battle, "turn.progress_changed", "dawn.investment_ultimate", typed_unit.unit_id,
                       target_id, ["domain.turn_order", "effect.action_advance", "target.ally"],
                       amount={"action_advance_percent": 100},
                       state_change={"field": "action_progress",
                                     "before": f"{before.numerator}/{before.denominator}",
                                     "after": f"{target.action_progress.numerator}/{target.action_progress.denominator}"},
                       caused_by=[action_id])
            if before < 1 <= target.action_progress:
                _emit_native(battle, "turn.ready", "dawn.investment_ultimate", target_id,
                           target_id, ["domain.turn_order", "trigger.action_advance"],
                           amount={"action_progress": f"{target.action_progress.numerator}/{target.action_progress.denominator}"},
                           caused_by=[action_id])
        if energy:
            _dispatch_change_energy(battle, target, engine.CHARACTER_TUNING["dawn"]["investment_energy"], "dawn.investment_ultimate.energy",
                                typed_unit.unit_id, caused_by=[action_id])
        if restore:
            _dispatch_change_sp(battle, engine.CHARACTER_TUNING["dawn"]["investment_sp"], "dawn.investment_ultimate", typed_unit.unit_id)
    elif typed_unit._core.character_code == _CHAR_DYLAN:
        targets = _dispatch_living_ids(battle, "enemy")
        if not targets:
            raise ValueError("Ambush requires at least one living enemy")
        _dispatch_change_energy(battle, typed_unit, -typed_unit.spec.ultimate_cost, "dylan.ambush")
        action_id = _dispatch_attack(battle, typed_unit, targets, "physical", engine.CHARACTER_TUNING["dylan"]["ultimate_quarters"],
                                 mechanic_id="dylan.ambush", distribution="full",
                                 target_shape="aoe")
        before = typed_unit.action_progress
        _shift_progress_ratio(typed_unit, 1, 1)
        _emit_native(battle, "turn.progress_changed", "dylan.ambush", typed_unit.unit_id,
                   typed_unit.unit_id,
                   ["domain.turn_order", "effect.action_advance", "target.self"],
                   amount={"action_advance_percent": 100},
                   state_change={"field": "action_progress",
                                 "before": f"{before.numerator}/{before.denominator}",
                                 "after": f"{typed_unit.action_progress.numerator}/{typed_unit.action_progress.denominator}"},
                   caused_by=[action_id])
        if before < 1 <= typed_unit.action_progress:
            _emit_native(battle, "turn.ready", "dylan.ambush", typed_unit.unit_id,
                       typed_unit.unit_id,
                       ["domain.turn_order", "trigger.action_advance"],
                       amount={"action_progress": f"{typed_unit.action_progress.numerator}/{typed_unit.action_progress.denominator}"},
                       caused_by=[action_id])
    elif typed_unit._core.character_code == _CHAR_AURORA:
        _dispatch_extra__prismatic_field(battle, typed_unit)
    elif typed_unit._core.character_code == _CHAR_ANGEL:
        _dispatch_extra__monsoon_spring(battle, typed_unit)
    elif typed_unit._core.character_code == _CHAR_LILY:
        targets = _dispatch_living_ids(battle, "enemy")
        if not targets:
            raise ValueError("Primordial Energy requires a living enemy")
        _dispatch_change_energy(battle, typed_unit, -typed_unit.spec.ultimate_cost, "lily.primordial_energy")
        action = _dispatch_attack(battle, typed_unit, targets, "magical", engine.CHARACTER_TUNING["lily"]["ultimate_quarters"], mechanic_id="lily.primordial_energy",
                              distribution="full", target_shape="aoe")
        _dispatch_extra__lily_amplify(battle, typed_unit, action)
    elif typed_unit._core.character_code == _CHAR_TSUNADE:
        targets = _dispatch_living_ids(battle, "enemy")
        if not targets:
            raise ValueError("Thrash requires at least one living enemy")
        _dispatch_change_energy(battle, typed_unit, -typed_unit.spec.ultimate_cost, "tsunade.thrash")
        attack = _dispatch_attack(battle, typed_unit, targets, "physical", engine.CHARACTER_TUNING["tsunade"]["ultimate_quarters"], mechanic_id="tsunade.thrash",
                              distribution="full", target_shape="aoe")
        success, event = _dispatch_extra__tsunade_roll(battle, typed_unit, "tsunade.thrash.attack_boost", engine.CHARACTER_TUNING["tsunade"]["boost_chance"],
                                             typed_unit.unit_id)
        if success and typed_unit.alive:
            _dispatch_extra__tsunade_boost(battle, typed_unit, event)
    elif typed_unit._core.character_code == _CHAR_LOGAN:
        targets = _dispatch_living_ids(battle, "enemy")
        if not targets:
            raise ValueError("Blood Thirst requires at least one living enemy")
        _dispatch_change_energy(battle, typed_unit, -typed_unit.spec.ultimate_cost, "logan.blood_thirst")
        _dispatch_extra__empower_blood_pact(battle, typed_unit)
        action = _dispatch_attack(battle, typed_unit, targets, "magical", engine.CHARACTER_TUNING["logan"]["ultimate_quarters"],
                              mechanic_id="logan.blood_thirst", distribution="full",
                              target_shape="aoe")
        if typed_unit.alive:
            if "logan.blood_thirst.taunt" not in typed_unit.spec.disabled_mechanics:
                for uid in _dispatch_living_ids(battle, "enemy"):
                    _dispatch_extra_apply_taunt(battle, uid, engine.CHARACTER_TUNING["logan"]["taunt"], engine.CHARACTER_TUNING["logan"]["taunt_turns"], typed_unit.unit_id, refresh=True,
                                     caused_by=[action])
    elif typed_unit._core.character_code == _CHAR_LUNA:
        if not _dispatch_living_ids(battle, "enemy"):
            raise ValueError("Meteor Shower requires at least one living enemy")
        _dispatch_change_energy(battle, typed_unit, -typed_unit.spec.ultimate_cost, "luna.meteor_shower")
        before = typed_unit.meteor_shower_charges
        typed_unit.meteor_shower_charges = 3
        activation_id = _emit_native(battle,
            "action.resolved", "luna.meteor_shower", typed_unit.unit_id,
            typed_unit.unit_id,
            ["domain.resource", "effect.buff", "trigger.action"],
            amount={"outcome": "activated", "charges_refilled": 3,
                    "immediate_launch_uses_charge": True},
            state_change={"field": "meteor_shower_charges", "before": before,
                          "after": typed_unit.meteor_shower_charges})
        typed_unit.meteor_shower_instance_id = activation_id
        _dispatch_extra__launch_meteor_shower_attack(battle, typed_unit, caused_by=[activation_id])
    else:
        raise ValueError("This unit has no implemented Ultimate")


cpdef object launch_meteor_shower_attack_fast(battle, actor, caused_by):
    cdef FastUnitState typed_unit
    if not isinstance(actor, FastUnitState):
        raise TypeError("Expected FastUnitState")
    typed_unit = <FastUnitState>actor
    if typed_unit.meteor_shower_charges <= 0 or not typed_unit.alive:
        return
    targets = _dispatch_living_ids(battle, "enemy")
    if not targets:
        return
    before = typed_unit.meteor_shower_charges
    typed_unit.meteor_shower_charges -= 1
    charge_event = _emit_native(battle,
        "resource.changed", "luna.meteor_shower", typed_unit.unit_id,
        typed_unit.unit_id, ["domain.resource", "trigger.reaction"],
        amount={"resource": "meteor_shower_charges", "spent": 1},
        state_change={"field": "meteor_shower_charges", "before": before,
                      "after": typed_unit.meteor_shower_charges},
        caused_by=caused_by)
    _dispatch_attack(battle, typed_unit, targets, "mixed", engine.CHARACTER_TUNING["luna"]["meteor_quarters"],
                 mechanic_id="luna.meteor_shower", distribution="distributed",
                 target_shape="aoe", caused_by=[*caused_by, charge_event])
    if typed_unit.meteor_shower_charges == 0:
        typed_unit.meteor_shower_instance_id = None


cpdef object attack_fast(battle, actor, target_ids, damage_type, multiplier_quarters, mechanic_id, distribution, target_shape=None, trigger_follow_up=True, echo_percent=None, echo_source_id=None, damage_increase_percent=0, amplification_sources=None, caused_by=None):
    cdef FastUnitState typed_unit
    if not isinstance(actor, FastUnitState):
        raise TypeError("Expected FastUnitState")
    typed_unit = <FastUnitState>actor
    targets = [_map_at(battle.units, uid) for uid in target_ids if _map_at(battle.units, uid).alive]
    if not targets:
        raise ValueError("Attack requires at least one living target")
    sources = list(amplification_sources or [])
    next_magical = (list(typed_unit.next_magical_amplification_sources)
                    if damage_type == "magical" else [])
    sources.extend(next_magical)
    if damage_type == "magical" and typed_unit.magical_amplification_turns:
        sources.append({"source_id": typed_unit.unit_id, "percent": 25,
                        "instance_id": typed_unit.magical_amplification_instance})
    if mechanic_id.endswith(".basic_attack"):
        sources.extend(typed_unit.basic_amplification_sources)
    if damage_increase_percent < 0:
        raise ValueError("Damage increase cannot be negative")
    base = engine.round_ratio(typed_unit.damage_attack * multiplier_quarters, 4)
    increased = engine.round_ratio(base * (100 + damage_increase_percent), 100)
    amplification = _sum_source_percent(sources)
    total = engine.round_ratio(increased * (100 + amplification), 100)
    if distribution == "distributed" and len(targets) > 1:
        base, remainder = divmod(total, len(targets))
        amounts = [base + (1 if i < remainder else 0) for i in range(len(targets))]
    else:
        amounts = [total] * len(targets)
    if target_shape is None:
        target_shape = "single" if len(targets) == 1 else "aoe"
    redirect = battle._taunt_redirects.pop(typed_unit.unit_id, None)
    context_tags = [f"target.{target_shape}", f"distribution.{distribution}"]
    ricochet_trigger = (
        typed_unit.side == "ally" and
        _any_ricochet(targets)
    )
    action_id = (_emit_compact_action(battle, mechanic_id, typed_unit.unit_id, damage_type,
                                      target_shape, distribution, caused_by)
                 if (_standard_battle(battle) and battle.minimal_events and battle.compact_events
                     and type(battle._event_log) is NativeEventLog)
                 else _emit_native(battle, "action.resolved", mechanic_id, typed_unit.unit_id, None,
                           ["trigger.action", f"damage.{damage_type}", *context_tags],
                           amount=(None if battle.minimal_events else
                                   {"outcome": "hit", "target_ids": target_ids,
                                   "multiplier_quarters": multiplier_quarters,
                                   "damage_distribution": distribution,
                                   "taunt_redirect": redirect}),
                           caused_by=caused_by, damage_type=damage_type,
                           target_shape=target_shape,
                           damage_distribution=distribution,
                           multiplier_quarters=multiplier_quarters))
    affected: list[str] = []
    source_damage_applied: list[tuple[str, int]] = []
    source_damage_events: list[str] = []
    reflect_hits: list[tuple[UnitState, str, int, int]] = []
    for target_index, (target, amount) in enumerate(zip(targets, amounts)):
        had_lethality_mark = (
            typed_unit._core.character_code == _CHAR_DYLAN and
            target.spec.side == "enemy" and
            target.marks.get("lethality", 0) > 0
        )
        hit = (_resolve_hit_native(battle, typed_unit, <FastUnitState>target, amount, damage_type, action_id)
               if battle.minimal_events and battle._fast_state and isinstance(target, FastUnitState)
               else NotImplemented)
        if hit is not NotImplemented:
            final_damage, critical, remaining_damage, applied, knockout = hit
        else:
            after_defense, defense_factor = _dispatch_extra__apply_defense(battle,
                typed_unit, target, amount, damage_type)
            vulnerability_percent = target.vulnerability_percent
            fortified = min(50, target.fortified_percent)
            adjusted = (engine._native_adjust_damage(after_defense, vulnerability_percent, fortified)
                        if battle.minimal_events and engine._native_adjust_damage else NotImplemented)
            if adjusted is NotImplemented:
                after_vulnerability = engine.round_ratio(after_defense * (100 + vulnerability_percent), 100)
                before_critical = engine.round_ratio(after_vulnerability * (100 - fortified), 100)
            else:
                after_vulnerability, before_critical = adjusted
            final_damage, critical = _dispatch_extra__critical_damage(battle, typed_unit.unit_id, before_critical)
            remaining_damage = _dispatch_extra__absorb_shields(battle, target, final_damage, action_id)
            applied = min(target.current_hp, remaining_damage)
            before = target.current_hp
            target.current_hp -= applied
            if target.current_hp == 0:
                if target.spec.side == "ally":
                    target.downed = True
                    knockout = "unit.knocked_out"
                else:
                    target.removed = True
                    knockout = "unit.removed"
            else:
                knockout = None
        damage_event_id = (
            _emit_compact_damage(
                battle, mechanic_id, typed_unit.unit_id, target.spec.unit_id,
                damage_type, target.spec.side, critical, target_shape, distribution,
                applied, final_damage - remaining_damage, action_id)
            if (_standard_battle(battle) and battle.minimal_events and battle.compact_events
                and type(battle._event_log) is NativeEventLog)
            else _emit_native(battle, "health.damage", mechanic_id, typed_unit.unit_id, target.spec.unit_id,
                   ["domain.health", "effect.damage", f"damage.{damage_type}",
                    "metric.hp_loss", f"target.{target.spec.side}",
                    *(["effect.critical"] if critical else []), *context_tags],
                   amount=({"applied": applied, "shield_absorbed": final_damage - remaining_damage}
                           if battle.minimal_events else
                          {"calculated": amount, "critical": critical,
                           "critical_multiplier": str(float(_dispatch_extra__critical_multiplier(battle, typed_unit.unit_id))) if critical else "1.0",
                           "damage_increase_percent": damage_increase_percent,
                           "amplification_percent": amplification,
                           "damage_before_amplification": increased,
                           "prevented": max(0, amount - after_defense),
                           "after_defense": after_defense,
                           "vulnerability_percent": vulnerability_percent,
                           "vulnerability_bonus": after_vulnerability - after_defense,
                           "final_before_hp_cap": final_damage,
                           "fortified_percent": fortified,
                           "fortified_prevented": after_vulnerability - before_critical,
                           "bonus_damage": max(0, after_vulnerability - amount),
                           "defense_factor": {
                               "numerator": defense_factor.numerator,
                               "denominator": defense_factor.denominator},
                           "attacker_attack": typed_unit.effective_attack,
                           "damage_attack": typed_unit.damage_attack,
                           "physical_defense": target.spec.stats.physical_defense,
                           "magical_defense": target.spec.stats.magical_defense,
                           "shield_absorbed": final_damage - remaining_damage,
                           "overkill": remaining_damage - applied, "applied": applied,
                           "damage_type": damage_type, "target_shape": target_shape,
                           "damage_distribution": distribution,
                           "multiplier_quarters": multiplier_quarters, "unit": "HP"}),
                   state_change=(None if battle.minimal_events else
                                 {"field": "current_hp", "before": before,
                                  "after": target.current_hp}), caused_by=[action_id],
                   damage_type=damage_type, target_shape=target_shape,
                   damage_distribution=distribution,
                   multiplier_quarters=multiplier_quarters))
        source_damage_events.append(damage_event_id)
        if target.reflect_effects or final_damage > remaining_damage:
            reflect_hits.append((target, damage_event_id, applied, final_damage - remaining_damage))
        if knockout:
            _emit_native(battle, knockout, mechanic_id, typed_unit.unit_id, target.spec.unit_id,
                       ["domain.health", "effect.knockout"], caused_by=[action_id])
            _dispatch_extra__remove_source_taunts(battle, target)
        if typed_unit._core.character_code == _CHAR_DYLAN and target.spec.side == "enemy":
            _dispatch_extra__resolve_lethality(battle, typed_unit, target, had_lethality_mark, action_id,
                                    critical=critical)
        affected.append(target.spec.unit_id)
        source_damage_applied.append((target.spec.unit_id, applied))
        if target.spec.side == "ally":
            _dispatch_change_energy(battle, target, 5, "trigger.hit", typed_unit.unit_id)
    for defender, hit_id, hp_lost, shield_absorbed in reflect_hits:
        _dispatch_extra__on_attack_received(battle, typed_unit, defender, hit_id, hp_lost, shield_absorbed)
    _dispatch_extra__siphon(battle, typed_unit, _sum_source_damage(source_damage_applied), action_id)
    if next_magical:
        for source in next_magical:
            if source in typed_unit.next_magical_amplification_sources:
                typed_unit.next_magical_amplification_sources.remove(source)
        _emit_native(battle, "status.removed", "system.next_magical_amplification",
                   typed_unit.unit_id, typed_unit.unit_id,
                   ["domain.status", "effect.buff", "effect.amplification"],
                   amount={"reason": "next_magical_attack_used"},
                   caused_by=[s["instance_id"] for s in next_magical])
    if ricochet_trigger:
        _dispatch_extra__resolve_ricochet(battle, typed_unit, source_damage_applied, damage_type, action_id,
                               source_damage_events)
    if typed_unit._core.character_code == _CHAR_LUNA:
        for target_id in affected:
            target = _map_at(battle.units, target_id)
            if target.alive and target.spec.side == "enemy":
                _dispatch_extra__apply_ricochet_mark(battle, typed_unit, target, action_id)
    if echo_percent is not None:
        _dispatch_extra_apply_echo(battle, echo_source_id or typed_unit.unit_id, source_damage_events, echo_percent)
    if trigger_follow_up and typed_unit.side == "ally" and typed_unit._core.character_code != _CHAR_SOUL:
        _dispatch_extra__trigger_soul_follow_up(battle, affected, action_id)
    _dispatch_extra__trigger_shade_desolated_prison(battle, typed_unit, action_id)
    if (typed_unit._core.character_code == _CHAR_TSUNADE and mechanic_id in {
            "tsunade.basic_attack", "tsunade.body_slam", "tsunade.thrash"}):
        if _any_opposing(battle, affected, typed_unit.side):
            _dispatch_extra__momentum(battle, typed_unit, 1, action_id, "attack_action")
    for uid in dict.fromkeys(affected):
        target = _map_at(battle.units, uid)
        if target.spec.character == "tsunade" and target.spec.side != typed_unit.side:
            _dispatch_extra__momentum(battle, target, 1, action_id, "attacked_by_entity", percent=10)
    _dispatch_extra__trigger_prismatic_field(battle, typed_unit, action_id)
    return action_id


cpdef object apply_ricochet_mark_fast(battle, actor, target, caused_by):
    cdef FastUnitState typed_unit
    if not isinstance(actor, FastUnitState):
        raise TypeError("Expected FastUnitState")
    typed_unit = <FastUnitState>actor
    if target.marks.get("ricochet", 0) > 0:
        return
    instance_id = f"evt_{battle.sequence + 1:05d}"
    instance_id = _emit_native(battle,
        "status.applied", "luna.ricochet", typed_unit.unit_id,
        target.spec.unit_id,
        ["domain.status", "effect.mark", "target.enemy"],
        amount={"mark": "ricochet", "duration": 2,
                "unit": "target_turns", "refresh_on_reapplication": False},
        state_change={"field": "marks.ricochet", "before": 0, "after": 2},
        caused_by=[caused_by],
        duration={"value": 2, "unit": "target_turns",
                  "tick_at": "turn_start", "remaining": 2},
        effect_instance_id=instance_id)
    target.marks["ricochet"] = 2
    target.mark_instance_ids["ricochet"] = instance_id
    target.ricochet_owner_id = typed_unit.unit_id


def resolve_ricochet_fast(battle, actor, source_damage, damage_type, caused_by, damage_events):
    cdef FastUnitState typed_unit
    if not isinstance(actor, FastUnitState):
        raise TypeError("Expected FastUnitState")
    typed_unit = <FastUnitState>actor
    owners = {_map_at(battle.units, uid).ricochet_owner_id for uid, _ in source_damage
              if _map_at(battle.units, uid).marks.get("ricochet", 0) > 0}
    for owner_id in sorted(owner for owner in owners if owner is not None):
        _dispatch_extra__resolve_owned_ricochet(battle, _map_at(battle.units, owner_id), source_damage,
                                    damage_type, caused_by, damage_events)


def resolve_owned_ricochet_fast(battle, actor, source_damage, damage_type, caused_by, damage_events):
    cdef FastUnitState typed_unit
    if not isinstance(actor, FastUnitState):
        raise TypeError("Expected FastUnitState")
    typed_unit = <FastUnitState>actor
    ricochet_amount = sum(
        engine.round_ratio(applied, 10) for _, applied in source_damage)
    if ricochet_amount <= 0:
        return
    recipients = [_map_at(battle.units, uid) for uid in _dispatch_living_ids(battle, "enemy")
                  if _map_at(battle.units, uid).marks.get("ricochet", 0) > 0
                  and _map_at(battle.units, uid).ricochet_owner_id == typed_unit.unit_id]
    if not recipients:
        return
    reaction_id = _emit_native(battle,
        "action.resolved", "luna.ricochet", typed_unit.unit_id, None,
        ["trigger.reaction", f"damage.{damage_type}", "target.aoe",
         "distribution.full"],
        amount={"outcome": "triggered", "source_damage_percent": 10,
                "source_damage_total": sum(value for _, value in source_damage),
                "source_targets": [uid for uid, _ in source_damage]},
        caused_by=[caused_by], damage_type=damage_type,
        target_shape="aoe", damage_distribution="full")
    total_hp_lost = 0
    for target in recipients:
        before = target.current_hp
        vulnerability_percent = target.vulnerability_percent
        final_amount = engine.round_ratio(ricochet_amount * (100 + vulnerability_percent), 100)
        final_amount = engine.round_ratio(final_amount * (100 - min(50, target.fortified_percent)), 100)
        remaining_damage = _dispatch_extra__absorb_shields(battle, target, final_amount, reaction_id)
        applied = min(before, remaining_damage)
        total_hp_lost += applied
        target.current_hp -= applied
        if target.current_hp == 0:
            if target.spec.side == "ally":
                target.downed = True
                knockout = "unit.knocked_out"
            else:
                target.removed = True
                knockout = "unit.removed"
        else:
            knockout = None
        _emit_native(battle,
            "health.damage", "luna.ricochet", typed_unit.unit_id,
            target.spec.unit_id,
            ["domain.health", "effect.damage", f"damage.{damage_type}",
             "metric.hp_loss", f"target.{target.spec.side}", "target.aoe",
             "distribution.full", "trigger.reaction"],
            amount={"calculated": ricochet_amount,
                    "after_defense": ricochet_amount,
                    "defense_ignored": True,
                    "vulnerability_percent": vulnerability_percent,
                    "final_before_hp_cap": final_amount,
                    "prevented": 0,
                    "shield_absorbed": final_amount - remaining_damage,
                    "overkill": remaining_damage - applied,
                    "applied": applied,
                    "source_damage_percent": 10,
                    "source_damage_total": sum(value for _, value in source_damage),
                    "unit": "HP"},
            state_change={"field": "current_hp", "before": before,
                          "after": target.current_hp},
            caused_by=[reaction_id], damage_type=damage_type,
            target_shape="aoe", damage_distribution="full")
        if knockout:
            _emit_native(battle, knockout, "luna.ricochet", typed_unit.unit_id,
                       target.spec.unit_id,
                       ["domain.health", "effect.knockout"],
                       caused_by=[reaction_id])
            _dispatch_extra__remove_source_taunts(battle, target)
    _dispatch_extra__siphon(battle, typed_unit, total_hp_lost, reaction_id)


cdef bint _resolve_native_reflect(object battle, object attacker, object defender,
                                  object damage_event_id, object absorbed) except -1:
    cdef FastUnitState source, target
    cdef NativeEffectVector effects
    cdef NativeReflectState effect
    cdef object item, reaction, lost
    cdef Py_ssize_t i
    cdef long long damage, amount
    if (not _dispatch_enabled(battle) or type(attacker) is not FastUnitState
            or type(defender) is not FastUnitState or type(absorbed) is not int
            or not -1000000000000 <= absorbed <= 1000000000000):
        return False
    source = <FastUnitState>attacker
    target = <FastUnitState>defender
    if absorbed <= 0 or source.downed or source.removed or source is target:
        return True
    if type(target.reflect_effects) is not NativeEffectVector:
        return False
    effects = <NativeEffectVector>target.reflect_effects
    for i in range(effects._size):
        item = effects._at(i)
        if (type(item) is not NativeReflectState
                or not -1000000 <= (<NativeReflectState>item).percent <= 1000000):
            return False
    damage = absorbed
    for i in range(effects._size):
        if source.downed or source.removed:
            break
        effect = <NativeReflectState>effects._at(i)
        amount = _round_signed_ratio(damage * effect.percent, 100)
        if not amount:
            continue
        reaction = _emit_native(battle, "action.resolved", "mechanic.reflect",
                                target.unit_id, source.unit_id,
                                ["trigger.reaction", "effect.reflect", "damage.true"],
                                amount={"source_damage": absorbed, "reflect_percent": effect.percent,
                                        "requested": amount, "grant_source_id": effect.source_id},
                                caused_by=[damage_event_id, effect.instance_id])
        lost = fixed_hp_damage_fast(battle, source, amount, target.unit_id,
                                    "mechanic.reflect", caused_by=[reaction], reaction=True)
        siphon_fast(battle, target, lost, reaction)
    return True


cpdef object resolve_reflect_fast(battle, attacker, defender, damage_event_id, absorbed):
    cdef FastUnitState typed_unit
    if not isinstance(attacker, FastUnitState):
        raise TypeError("Expected FastUnitState")
    typed_unit = <FastUnitState>attacker
    if _resolve_native_reflect(battle, attacker, defender, damage_event_id, absorbed):
        return
    if absorbed <= 0 or not typed_unit.alive or typed_unit is defender:
        return
    for effect in defender.reflect_effects:
        if not typed_unit.alive:
            break
        amount = engine.round_ratio(absorbed * effect.percent, 100)
        if not amount:
            continue
        reaction = _emit_native(battle,
            "action.resolved", "mechanic.reflect", defender.spec.unit_id, typed_unit.unit_id,
            ["trigger.reaction", "effect.reflect", "damage.true"],
            amount={"source_damage": absorbed, "reflect_percent": effect.percent,
                    "requested": amount, "grant_source_id": effect.source_id},
            caused_by=[damage_event_id, effect.instance_id])
        lost = _dispatch_extra__fixed_hp_damage(battle, typed_unit, amount, defender.spec.unit_id, "mechanic.reflect",
                                     caused_by=[reaction], amount_extra=None, distributed=False, reaction=True)
        _dispatch_extra__siphon(battle, defender, lost, reaction)


cpdef object on_attack_received_fast(battle, attacker, defender, damage_event_id, hp_lost, shield_absorbed):
    cdef FastUnitState typed_unit
    if not isinstance(attacker, FastUnitState):
        raise TypeError("Expected FastUnitState")
    typed_unit = <FastUnitState>attacker
    _dispatch_extra__resolve_reflect(battle, typed_unit, defender, damage_event_id, hp_lost + shield_absorbed)


cdef object _siphon_sources_native(object battle):
    cdef object formation = battle.formation["ally"]
    cdef object units = battle.units
    cdef NativeEffectVector order
    cdef NativeEffectMap roster
    cdef FastUnitState unit
    cdef object uid, value
    cdef Py_ssize_t i, slot
    cdef list sources = []
    if type(formation) is NativeEffectVector and type(units) is NativeEffectMap:
        order = <NativeEffectVector>formation
        roster = <NativeEffectMap>units
        for i in range(order._size):
            uid = order._at(i)
            slot = roster._find(uid)
            if slot < 0:
                break
            value = roster._values._at(slot)
            if type(value) is not FastUnitState:
                break
            unit = <FastUnitState>value
            if unit._core.character_code == _CHAR_LOGAN and "logan.blood_pact" not in unit.spec.disabled_mechanics:
                sources.append(uid)
        else:
            return sources
    return [uid for uid in formation
            if _map_at(units, uid).spec.character == "logan"
            and "logan.blood_pact" not in _map_at(units, uid).spec.disabled_mechanics]


cdef object _siphon_percent_native(object tuning, FastUnitState unit, list sources):
    cdef NativeEffectMap boosts
    cdef object uid, value, normal, empowered
    cdef long long total = 0
    if (type(tuning) is dict and type(unit.blood_pact_boosts) is NativeEffectMap
            and len(sources) <= 1000000):
        normal = tuning.get("siphon")
        empowered = tuning.get("empowered_siphon")
        if (type(normal) is int and type(empowered) is int
                and -1000000 <= normal <= 1000000 and -1000000 <= empowered <= 1000000):
            boosts = <NativeEffectMap>unit.blood_pact_boosts
            for uid in sources:
                if boosts._find(uid) >= 0:
                    total += empowered
                else:
                    total += normal
            return total
    return sum(tuning["empowered_siphon"] if uid in unit.blood_pact_boosts
               else tuning["siphon"] for uid in sources)


cpdef object siphon_fast(battle, actor, hp_lost, cause):
    cdef FastUnitState typed_unit
    if not isinstance(actor, FastUnitState):
        raise TypeError("Expected FastUnitState")
    typed_unit = <FastUnitState>actor
    if typed_unit.side != "ally" or not typed_unit.alive or hp_lost <= 0:
        return
    sources = _siphon_sources_native(battle)
    if not sources:
        return
    tuning = engine.CHARACTER_TUNING["logan"]
    percent = _siphon_percent_native(tuning, typed_unit, sources)
    requested = engine.round_ratio(hp_lost * percent, 100)
    before = typed_unit._get_hp()
    applied = min(requested, max(0, typed_unit.base_hp - before))
    typed_unit.current_hp += applied
    _emit_native(battle, "health.heal", "logan.blood_pact", sources[0], typed_unit.unit_id,
               ["domain.health", "effect.siphon", "effect.heal", "metric.hp_restored"],
               amount={"source_hp_lost": hp_lost, "percent": percent,
                       "source_ids": sources, "requested": requested,
                       "applied": applied, "unapplied": requested - applied, "unit": "HP"},
               state_change={"field": "current_hp", "before": before,
                             "after": typed_unit._get_hp()}, caused_by=[cause])


def empower_blood_pact_fast(battle, actor):
    cdef FastUnitState typed_unit
    if not isinstance(actor, FastUnitState):
        raise TypeError("Expected FastUnitState")
    typed_unit = <FastUnitState>actor
    if "logan.blood_pact" in typed_unit.spec.disabled_mechanics:
        return
    tuning = engine.CHARACTER_TUNING["logan"]
    for uid in _dispatch_living_ids(battle, "ally"):
        ally = _map_at(battle.units, uid)
        source = typed_unit.unit_id
        existing = ally.blood_pact_boosts.get(source)
        instance = existing["instance_id"] if existing else f"evt_{battle.sequence + 1:05d}"
        ally.blood_pact_boosts[source] = _pact_record(
            tuning["siphon_turns"], battle.turn_counter if battle.active_actor_id == uid else -1, instance)
        _emit_native(battle, "status.refreshed" if existing else "status.applied",
                   "logan.blood_pact.empowered", source, uid,
                   ["domain.status", "effect.buff", "effect.siphon"],
                   amount={"percent": tuning["empowered_siphon"]},
                   duration={"value": tuning["siphon_turns"], "unit": "target_turns",
                             "tick_at": "turn_end", "remaining": tuning["siphon_turns"]},
                   effect_instance_id=instance)


cpdef object fixed_hp_damage_fast(battle, target, amount, source_id, mechanic_id, caused_by=None, amount_extra=None, distributed=False, reaction=False):
    cdef FastUnitState typed_unit
    if not isinstance(target, FastUnitState):
        raise TypeError("Expected FastUnitState")
    typed_unit = <FastUnitState>target
    """Resolve fixed True damage, including Vulnerability and Fortified."""
    if not typed_unit.alive:
        return 0
    after_vulnerability = engine.round_ratio(amount * (100 + typed_unit.vulnerability_percent), 100)
    fortified = min(50, typed_unit.fortified_percent)
    final = engine.round_ratio(after_vulnerability * (100 - fortified), 100)
    critical = False
    if mechanic_id == "status.bleed":
        final, critical = _dispatch_extra__critical_damage(battle, source_id, final)
    before = typed_unit._get_hp()
    remaining = _absorb_shields_fast(battle, typed_unit, final, (caused_by or ["system"])[0])
    applied = min(before, remaining)
    typed_unit.current_hp -= applied
    if not typed_unit._get_hp():
        if typed_unit.side == "ally":
            typed_unit.downed = True
        else:
            typed_unit.removed = True
    context = (["target.aoe", "distribution.distributed", "trigger.reaction"] if distributed
               else ["trigger.reaction"] if reaction else [])
    _emit_native(battle, "health.damage", mechanic_id, source_id, typed_unit.unit_id,
               ["domain.health", "effect.damage", "damage.true", "metric.hp_loss",
                f"target.{typed_unit.side}", *(["effect.critical"] if critical else []), *context],
               amount={"calculated": amount, "critical": critical,
                       "critical_multiplier": str(float(_dispatch_extra__critical_multiplier(battle, source_id))) if critical else "1.0",
                       "after_defense": amount, "applied": applied,
                       "final_before_hp_cap": final, "overkill": remaining - applied,
                       "shield_absorbed": final - remaining,
                       "fortified_percent": fortified, "unit": "HP", **(amount_extra or {})},
               state_change={"field": "current_hp", "before": before, "after": typed_unit._get_hp()},
               caused_by=caused_by, damage_type="true",
               target_shape="aoe" if distributed else None,
               damage_distribution="distributed" if distributed else None)
    if not typed_unit._get_hp():
        _emit_native(battle, "unit.knocked_out" if typed_unit.downed else "unit.removed", mechanic_id,
                   source_id, typed_unit.unit_id, ["domain.health", "effect.knockout"])
        _dispatch_extra__remove_source_taunts(battle, typed_unit)
    return applied


def momentum_fast(battle, unit, count, cause, reason, *, percent=20):
    cdef FastUnitState typed_unit
    if not isinstance(unit, FastUnitState):
        raise TypeError("Expected FastUnitState")
    typed_unit = <FastUnitState>unit
    if (not typed_unit.alive or count <= 0
            or "tsunade.momentum" in typed_unit.spec.disabled_mechanics):
        return
    before = typed_unit.action_progress
    advance = percent * count
    _shift_progress_ratio(typed_unit, advance, 100)
    _emit_native(battle, "turn.progress_changed", "tsunade.momentum", typed_unit.unit_id,
               typed_unit.unit_id, ["domain.turn_order", "effect.action_advance", "target.self"],
               amount={"action_advance_percent": advance, "entity_count": count, "reason": reason},
               state_change={"field": "action_progress", "before": str(before),
                             "after": str(typed_unit.action_progress)}, caused_by=[cause])
    if before < 1 <= typed_unit.action_progress:
        _emit_native(battle, "turn.ready", "tsunade.momentum", typed_unit.unit_id, typed_unit.unit_id,
                   ["domain.turn_order", "trigger.action_advance"],
                   amount={"action_progress": str(typed_unit.action_progress)}, caused_by=[cause])


def dylan_critical_boost_fast(battle, actor):
    cdef FastUnitState typed_unit
    if not isinstance(actor, FastUnitState):
        raise TypeError("Expected FastUnitState")
    typed_unit = <FastUnitState>actor
    tuning = engine.CHARACTER_TUNING["dylan"]
    turns = tuning["critical_turns"]
    for boost in typed_unit.timed_critical_boosts:
        boost.remaining_turns = turns
        boost.applied_turn = battle.turn_counter
    if len(typed_unit.timed_critical_boosts) >= tuning["critical_max_stacks"]:
        for boost in typed_unit.timed_critical_boosts:
            _emit_native(battle, "status.refreshed", "dylan.basic_attack.critical_boost",
                       typed_unit.unit_id, typed_unit.unit_id,
                       ["domain.status", "effect.buff", "stat.critical_chance"],
                       amount={"duration": turns}, effect_instance_id=boost.instance_id)
        return
    before = typed_unit.effective_critical_chance
    instance = f"evt_{battle.sequence + 1:05d}"
    typed_unit.timed_critical_boosts.append(_new_effect("TimedCriticalBoostState", turns, instance, battle.turn_counter))
    _emit_native(battle, "status.applied", "dylan.basic_attack.critical_boost",
               typed_unit.unit_id, typed_unit.unit_id,
               ["domain.status", "effect.buff", "stat.critical_chance"],
               amount={"relative_percent": tuning["critical_boost"], "maximum_stacks": tuning["critical_max_stacks"]},
               state_change={"field": "critical_chance", "before": before, "after": typed_unit.effective_critical_chance},
               duration={"value": turns, "unit": "target_turns", "tick_at": "turn_end", "remaining": turns},
               effect_instance_id=instance)


def lily_amplify_fast(battle, actor, cause):
    cdef FastUnitState typed_unit
    if not isinstance(actor, FastUnitState):
        raise TypeError("Expected FastUnitState")
    typed_unit = <FastUnitState>actor
    if not typed_unit.alive:
        return
    refreshed = typed_unit.magical_amplification_turns > 0
    instance = typed_unit.magical_amplification_instance if refreshed else f"evt_{battle.sequence + 1:05d}"
    typed_unit.magical_amplification_turns = 2
    typed_unit.magical_amplification_applied_turn = (
        battle.turn_counter if battle.active_actor_id == typed_unit.unit_id else -1)
    typed_unit.magical_amplification_instance = instance
    _emit_native(battle, "status.refreshed" if refreshed else "status.applied",
               "lily.primordial_energy.amplification", typed_unit.unit_id, typed_unit.unit_id,
               ["domain.status", "effect.buff", "effect.amplification", "damage.magical"],
               amount={"percent": 25, "damage_type": "magical"},
               duration={"value": 2, "unit": "target_turns", "tick_at": "turn_end", "remaining": 2},
               caused_by=[cause], effect_instance_id=instance)
    for uid in _dispatch_living_ids(battle, typed_unit.side):
        if uid == typed_unit.unit_id:
            continue
        ally = _map_at(battle.units, uid)
        existing = next((s for s in ally.next_magical_amplification_sources
                         if s["source_id"] == typed_unit.unit_id), None)
        if existing:
            ally.next_magical_amplification_sources.remove(existing)
        event = _emit_native(battle, "status.refreshed" if existing else "status.applied",
                           "lily.primordial_energy.ally_amplification",
                           typed_unit.unit_id, uid,
                           ["domain.status", "effect.buff", "effect.amplification", "damage.magical"],
                           amount={"percent": 25, "damage_type": "magical", "uses": 1},
                           caused_by=[cause])
        ally.next_magical_amplification_sources.append(
            _amplification_record(typed_unit.unit_id, 25, event))


def apply_stun_fast(battle, target_id, turns, source_id, *, caused_by=None):
    cdef FastUnitState typed_unit
    typed_unit = <FastUnitState>_map_at(battle.units, target_id)
    source = _map_get(battle.units, source_id)
    if source and "status.stun" in source.spec.disabled_mechanics:
        return
    if turns <= 0:
        raise ValueError("Stun duration must be a positive whole number")
    typed_unit = _map_at(battle.units, target_id)
    if not typed_unit.alive:
        raise ValueError("Stun requires a living target")
    if typed_unit.stunned_turns:
        raise ValueError("Refreshing or stacking an existing Stun is not standardized yet")
    typed_unit.stunned_turns = turns
    instance_id = _emit_native(battle, "status.applied", "status.stun", source_id, target_id,
               ["domain.status", "effect.debuff", "effect.control", "target.ally" if typed_unit.side == "ally" else "target.enemy"],
               amount={"duration": turns, "unit": "target_turns"},
               state_change={"field": "stunned_turns", "before": 0, "after": turns},
               duration={"value": turns, "unit": "target_turns",
                         "tick_at": "turn_start", "remaining": turns}, caused_by=caused_by)
    typed_unit.stun_instance_id = instance_id


def grant_shield_fast(battle, target_id, amount, source_id, *, caused_by=None, mechanic_id='logan.blood_shield'):
    cdef FastUnitState typed_unit
    typed_unit = <FastUnitState>_map_at(battle.units, target_id)
    if amount < 0:
        raise ValueError("Shield cannot be negative")
    typed_unit = _map_at(battle.units, target_id)
    if not typed_unit.alive:
        raise ValueError("Shield requires a living target")
    if not amount:
        return 0
    before = sum(s.amount for s in typed_unit.shields)
    instance = _emit_native(battle,
        "shield.granted", mechanic_id, source_id, target_id,
        ["domain.health", "effect.shield"],
        amount={"granted": amount, "unit": "HP"},
        state_change={"field": "shield", "before": before, "after": before + amount},
        caused_by=caused_by, duration={"unit": "until_depleted"})
    typed_unit.shields.append(_new_effect("ShieldState", amount, source_id, instance))
    return amount


def apply_reflect_fast(battle, target_id, percent, turns, source_id, *, caused_by=None):
    cdef FastUnitState typed_unit
    typed_unit = <FastUnitState>_map_at(battle.units, target_id)
    """Grant a timed Reflect source. Each source is tracked independently."""
    percent = engine.round_percent(percent)
    if percent <= 0 or type(turns) is not int or turns <= 0:
        raise ValueError("Reflect percentage and duration must be positive")
    typed_unit = _map_at(battle.units, target_id)
    if not typed_unit.alive:
        raise ValueError("Reflect requires a living target")
    if source_id not in battle.units:
        raise ValueError("Reflect requires a valid source")
    instance = _emit_native(battle,
        "status.applied", "status.reflect", source_id, target_id,
        ["domain.status", "effect.buff", "effect.reflect"],
        amount={"reflect_percent": percent}, caused_by=caused_by,
        duration={"value": turns, "unit": "target_turns",
                  "tick_at": "turn_end", "remaining": turns})
    typed_unit.reflect_effects.append(_new_effect("ReflectState",
        source_id, percent, turns, instance, battle.turn_counter))
    return instance


def resolve_taunt_fast(battle, actor_id, normal_target, shape='single'):
    cdef FastUnitState typed_unit
    typed_unit = <FastUnitState>_map_at(battle.units, actor_id)
    """Override a primary target in application order; AoE has no primary."""
    typed_unit = _map_at(battle.units, actor_id)
    battle._taunt_redirects.pop(actor_id, None)
    if shape == "aoe":
        return normal_target
    rng = getattr(battle, "rng", battle.target_random)
    for taunt in list(typed_unit.taunts):
        source = _map_get(battle.units, taunt.source_id)
        if source is not None and source.downed:
            continue
        if source is None or source.removed:
            typed_unit.taunts.remove(taunt)
            _emit_native(battle, "status.expired", "status.taunt", taunt.source_id, actor_id,
                       ["domain.status", "effect.debuff", "effect.taunt"],
                       amount={"reason": "source_unavailable"},
                       effect_instance_id=taunt.instance_id)
            continue
        chance = _dispatch_extra__proc_chance(battle, source, taunt.percent)
        roll, success = engine.roll_percent(rng, chance)
        _emit_native(battle, "chance.rolled", "status.taunt", taunt.source_id, actor_id,
                   ["domain.random", "domain.targeting", "effect.taunt"],
                   amount={"roll": roll, "chance_percent": chance,
                           "success": success},
                   effect_instance_id=taunt.instance_id)
        if success:
            if normal_target is not None and normal_target != taunt.source_id:
                battle._taunt_redirects[actor_id] = {
                    "source_id": taunt.source_id, "normal_target": normal_target}
            return taunt.source_id
    return normal_target


def apply_vulnerability_fast(battle, target_id, percent, turns, source_id, *, caused_by=None, mechanic_id='status.vulnerability'):
    cdef FastUnitState typed_unit
    typed_unit = <FastUnitState>_map_at(battle.units, target_id)
    """Add a timed Vulnerability source; percentages stack additively."""
    percent = engine.round_percent(percent)
    if percent <= 0 or turns <= 0:
        raise ValueError("Vulnerability percent and duration must be positive whole numbers")
    typed_unit = _map_at(battle.units, target_id)
    if not typed_unit.alive:
        raise ValueError("Vulnerability requires a living target")
    before = typed_unit.vulnerability_percent
    instance_id = f"evt_{battle.sequence + 1:05d}"
    instance_id = _emit_native(battle,
        "status.applied", mechanic_id, source_id, target_id,
        ["domain.status", "effect.debuff",
         "target.ally" if typed_unit.side == "ally" else "target.enemy"],
        amount={"vulnerability_percent": percent,
                "unit": "percentage_points"},
        state_change={"field": "vulnerability_percent", "before": before,
                      "after": before + percent},
        caused_by=caused_by,
        duration={"value": turns, "unit": "target_turns",
                  "tick_at": "turn_start", "remaining": turns},
        effect_instance_id=instance_id)
    typed_unit.vulnerability_effects.append(_new_effect("VulnerabilityState",
        percent=percent, remaining_turns=turns, instance_id=instance_id,
        source_id=source_id))
    return instance_id


def apply_shred_fast(battle, target_id, percent, turns, source_id, *, kind='both', mechanic_id='status.shred', caused_by=None, stack_group=None):
    cdef FastUnitState typed_unit
    typed_unit = <FastUnitState>_map_at(battle.units, target_id)
    """Apply a timed Defense reduction. Each source is tracked independently."""
    if kind not in {"both", "physical", "magical"}:
        raise ValueError("Shred kind must be both, physical, or magical")
    percent = engine.round_percent(percent)
    if type(turns) is not int or percent <= 0 or turns <= 0:
        raise ValueError("Shred percent and duration must be positive")
    typed_unit = _map_at(battle.units, target_id)
    if not typed_unit.alive:
        raise ValueError("Shred requires a living target")
    before = typed_unit.effective_defenses
    instance_id = f"evt_{battle.sequence + 1:05d}"
    typed_unit.shred_effects.append(_new_effect("ShredState", kind, percent, turns, instance_id, source_id, stack_group))
    after = typed_unit.effective_defenses
    tags = ["domain.status", "effect.debuff", "effect.shred"]
    if kind in {"both", "physical"}:
        tags.append("effect.physical_shred")
    if kind in {"both", "magical"}:
        tags.append("effect.magical_shred")
    _emit_native(battle, "status.applied", mechanic_id, source_id, target_id, tags,
               amount={"shred_kind": kind, "shred_percent": percent},
               state_change={"field": "defenses", "before": list(before), "after": list(after)},
               duration={"value": turns, "unit": "target_turns",
                         "tick_at": "turn_start", "remaining": turns},
               caused_by=caused_by, effect_instance_id=instance_id)
    return instance_id


def apply_attack_boost_fast(battle, target_id, percent, source_id, *, maximum_stacks=5):
    cdef FastUnitState typed_unit
    typed_unit = <FastUnitState>_map_at(battle.units, target_id)
    percent = engine.round_percent(percent)
    typed_unit = _map_at(battle.units, target_id)
    if percent <= 0 or maximum_stacks < 1 or not typed_unit.alive:
        raise ValueError("Attack Boost requires a living target and positive values")
    before = typed_unit.attack_boost_percent
    typed_unit.attack_boost_percent = min(percent * maximum_stacks, before + percent)
    _emit_native(battle, "status.applied", "status.attack_boost", source_id, target_id,
               ["domain.status", "effect.buff", "effect.attack_boost"],
               amount={"percent": percent, "total_percent": typed_unit.attack_boost_percent,
                       "permanent": True, "maximum_stacks": maximum_stacks},
               state_change={"field": "attack_boost_percent", "before": before,
                             "after": typed_unit.attack_boost_percent})


def apply_bleed_fast(battle, target_id, source_id, *, maximum_stacks=10):
    cdef FastUnitState typed_unit
    typed_unit = <FastUnitState>_map_at(battle.units, target_id)
    typed_unit = _map_at(battle.units, target_id)
    if maximum_stacks < 1:
        raise ValueError("Bleed stack cap must be positive")
    if not typed_unit.alive or len(typed_unit.bleed_stacks) >= maximum_stacks:
        return False
    before = len(typed_unit.bleed_stacks)
    instance = _emit_native(battle, "status.applied", "status.bleed", source_id, target_id,
                          ["domain.status", "effect.dot"],
                          amount={"percent": 2, "stacks": before + 1},
                          state_change={"field": "bleed_stacks", "before": before, "after": before + 1})
    typed_unit.bleed_stacks.append(_bleed_record(source_id, instance))
    return True


def apply_echo_fast(battle, source_id, damage_event_ids, percent):
    cdef FastUnitState typed_unit
    typed_unit = <FastUnitState>_map_at(battle.units, source_id)
    """Echo one completed attack's actual HP loss to all living opponents."""
    percent = engine.round_percent(percent)
    if percent < 0:
        raise ValueError("Percentage must be nonnegative")
    typed_unit = _map_at(battle.units, source_id)
    if not damage_event_ids or len(set(damage_event_ids)) != len(damage_event_ids):
        raise ValueError("Echo requires unique damage events from one attack")
    native_side = "enemy" if typed_unit.side == "ally" else "ally"
    native_total = _echo_total_native(battle, damage_event_ids, native_side)
    if native_total is not NotImplemented:
        return _echo_apply(battle, typed_unit, source_id, damage_event_ids, percent, native_side, native_total)
    def event_by_id(uid):
        try:
            index = int(uid.removeprefix("evt_")) - 1
            event = battle._event_log[index] if 0 <= index < len(battle._event_log) else None
            return event if event and event["event_id"] == uid else None
        except (ValueError, TypeError, AttributeError):
            return None

    hits = [event_by_id(uid) for uid in damage_event_ids]
    opposing_side = "enemy" if typed_unit.side == "ally" else "ally"
    if any(hit is None or hit["event_type"] != "health.damage"
           or hit["target_id"] not in battle.units
           or battle.units[hit["target_id"]].spec.side != opposing_side
           or "trigger.reaction" in hit["tags"]
           or not hit["caused_by"] for hit in hits):
        raise ValueError("Echo requires original attack damage against opponents")
    if len({hit["caused_by"][0] for hit in hits}) != 1:
        raise ValueError("Echo damage events must belong to one attack")
    action = event_by_id(hits[0]["caused_by"][0])
    if action is None or action["event_type"] != "action.resolved":
        raise ValueError("Echo requires damage from a resolved attack")
    action_id = action["event_id"]
    action_index = int(action_id.removeprefix("evt_")) - 1
    all_hits = {event["event_id"] for event in battle._event_log[action_index + 1:]
                if event["event_type"] == "health.damage"
                and event["caused_by"] == [action_id]
                and event["target_id"] in battle.units
                and battle.units[event["target_id"]].spec.side == opposing_side
                and "trigger.reaction" not in event["tags"]}
    if set(damage_event_ids) != all_hits:
        raise ValueError("Echo requires all opposing targets from the attack")
    total_lost = sum(hit["amount"]["applied"] for hit in hits)
    total_echo = engine.round_ratio(total_lost * percent, 100)
    recipients = [_map_at(battle.units, uid) for uid in _dispatch_living_ids(battle, opposing_side)]
    if not recipients or total_echo == 0:
        return
    echo_id = _emit_native(battle,
        "action.resolved", "mechanic.echo", source_id, None,
        ["trigger.reaction", "damage.true", "target.aoe", "distribution.distributed"],
        amount={"outcome": "triggered", "echo_percent": percent,
                "source_hp_lost": total_lost, "echo_pool": total_echo},
        caused_by=damage_event_ids, damage_type="true", target_shape="aoe",
        damage_distribution="distributed")
    base, remainder = divmod(total_echo, len(recipients))
    echo_lost = 0
    for index, target in enumerate(recipients):
        share = base + (index < remainder)
        echo_lost += _dispatch_extra__fixed_hp_damage(battle,
            target, share, source_id, "mechanic.echo", caused_by=[echo_id],
            distributed=True,
            amount_extra={"echo_percent": percent, "source_hp_lost": total_lost,
                          "echo_pool": total_echo})
    _dispatch_extra__siphon(battle, typed_unit, echo_lost, echo_id)


def _echo_apply(battle, typed_unit, source_id, damage_event_ids, percent, opposing_side, total_lost):
    total_echo = engine.round_ratio(total_lost * percent, 100)
    recipients = [_map_at(battle.units, uid) for uid in _dispatch_living_ids(battle, opposing_side)]
    if not recipients or total_echo == 0:
        return
    echo_id = _emit_native(battle,
        "action.resolved", "mechanic.echo", source_id, None,
        ["trigger.reaction", "damage.true", "target.aoe", "distribution.distributed"],
        amount={"outcome": "triggered", "echo_percent": percent,
                "source_hp_lost": total_lost, "echo_pool": total_echo},
        caused_by=damage_event_ids, damage_type="true", target_shape="aoe",
        damage_distribution="distributed")
    base, remainder = divmod(total_echo, len(recipients))
    echo_lost = 0
    for index, target in enumerate(recipients):
        share = base + (index < remainder)
        echo_lost += _dispatch_extra__fixed_hp_damage(battle,
            target, share, source_id, "mechanic.echo", caused_by=[echo_id],
            distributed=True,
            amount_extra={"echo_percent": percent, "source_hp_lost": total_lost,
                          "echo_pool": total_echo})
    _dispatch_extra__siphon(battle, typed_unit, echo_lost, echo_id)


def apply_recoil_fast(battle, target_id, percent, source_id, *, caused_by=None):
    cdef FastUnitState typed_unit
    typed_unit = <FastUnitState>_map_at(battle.units, target_id)
    percent = engine.round_percent(percent)
    if percent < 0:
        raise ValueError("Recoil percentage cannot be negative")
    typed_unit = _map_at(battle.units, target_id)
    amount = engine.round_ratio(typed_unit.base_hp * percent, 100)
    return _dispatch_extra__fixed_hp_damage(battle, typed_unit, amount, source_id, "toll.recoil", caused_by=caused_by)


def apply_slow_fast(battle, target_id, percent, turns, source_id, mechanic_id, *, caused_by=None):
    cdef FastUnitState typed_unit
    typed_unit = <FastUnitState>_map_at(battle.units, target_id)
    """Slow sources add together and refresh independently on reapplication."""
    percent = engine.round_percent(percent)
    if percent < 0 or turns < 1:
        raise ValueError("Slow requires a nonnegative percentage and positive duration")
    typed_unit = _map_at(battle.units, target_id)
    if not typed_unit.alive:
        return
    typed_unit.slows = NativeEffectVector(
        e for e in typed_unit.slows
        if (e["source_id"], e["mechanic_id"]) != (source_id, mechanic_id))
    typed_unit.slows.append(_slow_record(source_id, mechanic_id, percent, turns))
    _emit_native(battle, "status.applied", mechanic_id, source_id, target_id,
               ["domain.status", "effect.debuff", "effect.slow"],
               amount={"percent": percent}, duration={"value": turns, "unit": "target_turns",
                                                      "remaining": turns}, caused_by=caused_by)


def heal_flat_fast(battle, target_id, amount, source_id, mechanic_id, *, caused_by=None):
    cdef FastUnitState typed_unit
    typed_unit = <FastUnitState>_map_at(battle.units, target_id)
    if amount < 0:
        raise ValueError("Healing cannot be negative")
    typed_unit = _map_at(battle.units, target_id)
    if not typed_unit.alive:
        return 0
    before = typed_unit._get_hp()
    applied = min(amount, max(0, typed_unit.base_hp - before))
    typed_unit.current_hp += applied
    _emit_native(battle, "health.heal", mechanic_id, source_id, target_id,
               ["domain.health", "effect.heal", "metric.hp_restored"],
               amount={"requested": amount, "applied": applied,
                       "unapplied": amount - applied, "unit": "HP"},
               state_change={"field": "current_hp", "before": before,
                             "after": typed_unit._get_hp()}, caused_by=caused_by)
    return applied


cpdef object heal_fast(battle, target_id, percent, source_id):
    cdef FastUnitState typed_unit
    typed_unit = <FastUnitState>_map_at(battle.units, target_id)
    """Heal a living unit by a percent of max HP, capped at max HP."""
    percent = engine.round_percent(percent)
    if percent < 0:
        raise ValueError("Heal percentage cannot be negative")
    typed_unit = _map_at(battle.units, target_id)
    if not typed_unit.alive:
        raise ValueError("Downed or removed units cannot be healed")
    requested = engine.round_ratio(typed_unit.base_hp * percent, 100)
    before = typed_unit._get_hp()
    applied = min(requested, max(0, typed_unit.base_hp - before))
    typed_unit.current_hp += applied
    _emit_native(battle, "health.heal", source_id, source_id, target_id,
               ["domain.health", "effect.heal", "metric.hp_restored"],
               amount={"requested": requested, "applied": applied,
                       "unapplied": requested - applied, "unit": "HP"},
               state_change={"field": "current_hp", "before": before,
                             "after": typed_unit._get_hp()})
    return applied


cpdef object overheal_fast(battle, target_id, percent, source_id):
    cdef FastUnitState typed_unit
    typed_unit = <FastUnitState>_map_at(battle.units, target_id)
    """Fill missing HP, then add any surplus above max HP."""
    percent = engine.round_percent(percent)
    if percent < 0:
        raise ValueError("Overheal percentage cannot be negative")
    typed_unit = _map_at(battle.units, target_id)
    if not typed_unit.alive:
        raise ValueError("Downed or removed units cannot be Overhealed")
    maximum = typed_unit.base_hp
    if typed_unit._get_hp() > maximum:
        raise ValueError("Overheal can only be applied at or below maximum HP")
    requested = engine.round_ratio(maximum * percent, 100)
    before = typed_unit._get_hp()
    hp_filled = min(requested, maximum - before)
    overheal_added = requested - hp_filled
    typed_unit.current_hp += requested
    _emit_native(battle, "health.overheal", source_id, source_id, target_id,
               ["domain.health", "effect.overheal", "metric.hp_restored",
                "metric.overheal_added"],
               amount={"requested": requested, "hp_filled": hp_filled,
                       "overheal_added": overheal_added, "unit": "HP"},
               state_change={"field": "current_hp", "before": before,
                             "after": typed_unit._get_hp()})
    return hp_filled, overheal_added


cpdef object revive_fast(battle, target_id, percent, source_id):
    cdef FastUnitState typed_unit
    typed_unit = <FastUnitState>_map_at(battle.units, target_id)
    """Revive a downed ally at a percent of max HP."""
    percent = engine.round_percent(percent)
    if percent < 0:
        raise ValueError("Revive percentage cannot be negative")
    typed_unit = _map_at(battle.units, target_id)
    if typed_unit.side != "ally" or not typed_unit.downed:
        raise ValueError("Only a downed ally can be revived")
    restored = engine.round_ratio(typed_unit.base_hp * percent, 100)
    if restored <= 0:
        raise ValueError("Revive must restore at least 1 HP")
    before = typed_unit._get_hp()
    typed_unit.current_hp = restored
    typed_unit.downed = False
    action_id = _emit_native(battle, "health.revive_restore", source_id, source_id, target_id,
                           ["domain.health", "effect.revival", "metric.hp_restored"],
                           amount={"requested": restored,
                                   "overheal_added": max(0, restored - typed_unit.base_hp),
                                   "unit": "HP"},
                           state_change={"field": "current_hp", "before": before,
                                         "after": typed_unit._get_hp()})
    _emit_native(battle, "unit.revived", source_id, source_id, target_id,
               ["domain.health", "effect.revival", "metric.units_revived"],
               caused_by=[action_id])
    return restored


cpdef object vitality_fast(battle, target_id, percent, source_id):
    cdef FastUnitState typed_unit
    typed_unit = <FastUnitState>_map_at(battle.units, target_id)
    """Increase max HP while preserving the current-to-max HP ratio."""
    percent = engine.round_percent(percent)
    if percent < 0:
        raise ValueError("Vitality percentage cannot be negative")
    typed_unit = _map_at(battle.units, target_id)
    if typed_unit.removed:
        raise ValueError("Removed enemies cannot receive Vitality")
    old_max = typed_unit.base_hp
    new_max = engine.round_ratio(old_max * (100 + percent), 100)
    return _dispatch_extra__set_max_hp(battle, typed_unit, new_max, source_id, percent)


cpdef object set_max_hp_fast(battle, target, new_max, source_id, percent):
    cdef FastUnitState typed_unit
    typed_unit = <FastUnitState>target
    old_max = typed_unit.base_hp
    target_id = typed_unit.unit_id
    if new_max <= old_max:
        if new_max == old_max:
            return old_max, typed_unit._get_hp()
    before_current = typed_unit._get_hp()
    new_current = (0 if typed_unit.downed else
                   engine.round_ratio(before_current * new_max, old_max))
    typed_unit.spec = engine.replace(typed_unit.spec, stats=engine.replace(typed_unit.spec.stats, hp=new_max))
    typed_unit.current_hp = new_current
    event_id = _emit_native(battle, "health.max_changed", source_id, source_id, target_id,
                          ["domain.health", "effect.vitality"],
                          amount={"percent": percent, "unit": "HP"},
                          state_change={"field": "max_hp", "before": old_max,
                                        "after": new_max})
    _emit_native(battle, "health.current_changed", source_id, source_id, target_id,
               ["domain.health", "effect.vitality"],
               amount={"reason": "preserve_hp_ratio", "unit": "HP"},
               state_change={"field": "current_hp", "before": before_current,
                             "after": new_current}, caused_by=[event_id])
    return new_max, new_current


cpdef object tsunade_roll_fast(battle, actor, mechanic, chance, target_id=None):
    cdef FastUnitState typed_unit
    typed_unit = <FastUnitState>actor
    chance = _dispatch_extra__proc_chance(battle, typed_unit, chance)
    roll, success = _roll_percent(battle.mechanic_rng, chance)
    event = _emit_native(battle, "chance.rolled", mechanic, typed_unit.unit_id, target_id,
                       ["domain.random"], amount={"chance_percent": chance,
                       "roll": roll, "success": success})
    return success, event


def tsunade_boost_fast(battle, actor, cause):
    cdef FastUnitState typed_unit
    typed_unit = <FastUnitState>actor
    if not typed_unit.alive:
        return
    if len(typed_unit.timed_attack_boosts) >= 2:
        for boost in typed_unit.timed_attack_boosts:
            before = boost.remaining_turns
            boost.remaining_turns = 2
            boost.applied_turn = battle.turn_counter if battle.active_actor_id == typed_unit.unit_id else -1
            _emit_native(battle, "status.refreshed", "tsunade.thrash.attack_boost",
                       typed_unit.unit_id, typed_unit.unit_id,
                       ["domain.status", "effect.buff", "effect.attack_boost"],
                       amount={"percent": engine.CHARACTER_TUNING["tsunade"]["attack_boost"], "maximum_stacks": 2},
                       state_change={"field": "attack_boost_duration", "before": before, "after": 2},
                       duration={"value": 2, "unit": "target_turns", "tick_at": "turn_end", "remaining": 2},
                       caused_by=[cause], effect_instance_id=boost.instance_id)
        return
    instance = f"evt_{battle.sequence + 1:05d}"
    before = typed_unit.effective_attack
    typed_unit.timed_attack_boosts.append(_new_effect("TimedAttackBoostState",
        engine.CHARACTER_TUNING["tsunade"]["attack_boost"], 2, instance, typed_unit.unit_id,
        battle.turn_counter if battle.active_actor_id == typed_unit.unit_id else -1))
    _emit_native(battle, "status.applied", "tsunade.thrash.attack_boost", typed_unit.unit_id,
               typed_unit.unit_id, ["domain.status", "effect.buff", "effect.attack_boost"],
               amount={"percent": engine.CHARACTER_TUNING["tsunade"]["attack_boost"], "maximum_stacks": 2}, state_change={"field": "effective_attack",
               "before": before, "after": typed_unit.effective_attack},
               duration={"value": 2, "unit": "target_turns", "tick_at": "turn_end",
                         "remaining": 2}, caused_by=[cause], effect_instance_id=instance)


def apply_basic_amplification_fast(battle, target_id, percent, source_id, *, mechanic_id='effect.amplification', caused_by=None):
    cdef FastUnitState typed_unit
    typed_unit = <FastUnitState>_map_at(battle.units, target_id)
    """Add a source of Amplification to the target's next Basic Attack."""
    percent = engine.round_percent(percent)
    if percent < 0:
        raise ValueError("Percentage must be nonnegative")
    typed_unit = _map_at(battle.units, target_id)
    if not typed_unit.alive:
        raise ValueError("Amplification requires a living target")
    before = typed_unit.next_basic_amplification_percent
    typed_unit.next_basic_amplification_percent += percent
    effect_id = _emit_native(battle,
        "status.applied", mechanic_id, source_id, target_id,
        ["domain.status", "effect.buff", "effect.amplification"],
        amount={"amplification_percent": percent, "uses": 1},
        state_change={"field": "next_basic_amplification_percent", "before": before,
                      "after": typed_unit.next_basic_amplification_percent},
        caused_by=caused_by)
    typed_unit.basic_amplification_sources.append(
        _amplification_record(source_id, percent, effect_id))


def remove_source_taunts_fast(battle, source):
    cdef FastUnitState typed_unit
    typed_unit = <FastUnitState>source
    if typed_unit.removed:
        _dispatch_extra__transfer_radiant_glow(battle, typed_unit)
    if typed_unit.prismatic_field_turns:
        typed_unit.prismatic_field_turns = 0
        for uid in battle.formation[typed_unit.side]:
            _map_at(battle.units, uid).field_attack_bonuses.pop(typed_unit.unit_id, None)
        _emit_native(battle, "status.expired", "aurora.prismatic_field", typed_unit.unit_id,
                   typed_unit.unit_id, ["domain.status", "effect.buff", "effect.attack_boost"],
                   amount={"reason": "source_unavailable"})
    for unit in battle.units.values():
        for taunt in list(unit.taunts):
            if taunt.source_id == typed_unit.unit_id:
                unit.taunts.remove(taunt)
                _emit_native(battle, "status.expired", "status.taunt", taunt.source_id,
                           unit.spec.unit_id, ["domain.status", "effect.debuff", "effect.taunt"],
                           amount={"reason": "source_unavailable"},
                           effect_instance_id=taunt.instance_id)


cpdef object change_energy_fast(battle, unit, delta, mechanic_id, actor_id=None, caused_by=None):
    cdef long long old_energy, change, cost, new_energy
    cdef FastUnitState typed_unit
    typed_unit = <FastUnitState>unit
    # Outcome-only battles omit resource payloads. Keep the common integer
    # path in C arithmetic and retain the reference path for unusual values.
    if (battle.minimal_events and battle.compact_events
            and type(delta) is int and typed_unit._core.energy_is_native
            and type(typed_unit.spec.ultimate_cost) is int
            and abs(delta) <= 1152921504606846976
            and abs(typed_unit.spec.ultimate_cost) <= 1152921504606846976):
        old_energy = typed_unit._core.energy_native
        change = delta
        cost = typed_unit.spec.ultimate_cost
        new_energy = old_energy + change
        if new_energy < 0:
            new_energy = 0
        if new_energy > cost:
            new_energy = cost
        typed_unit._core.energy_native = new_energy
        if typed_unit.side == "ally" and (old_energy >= cost) != (new_energy >= cost):
            if new_energy >= cost:
                battle._energy_ready_allies.add(typed_unit.unit_id)
            else:
                battle._energy_ready_allies.discard(typed_unit.unit_id)
        _omit_native(battle)
        return
    before = typed_unit._get_energy()
    typed_unit.energy = min(typed_unit.spec.ultimate_cost, max(0, typed_unit.energy + delta))
    if (battle.minimal_events and typed_unit.side == "ally"
            and (before >= typed_unit.spec.ultimate_cost) != (typed_unit._get_energy() >= typed_unit.spec.ultimate_cost)):
        if typed_unit._get_energy() >= typed_unit.spec.ultimate_cost:
            battle._energy_ready_allies.add(typed_unit.unit_id)
        else:
            battle._energy_ready_allies.discard(typed_unit.unit_id)
    if battle.minimal_events and battle.compact_events:
        _omit_native(battle)
        return
    _emit_native(battle, "resource.changed", mechanic_id, actor_id or typed_unit.unit_id,
               typed_unit.unit_id, ["domain.resource"],
               amount={"resource": "ultimate_energy", "requested_delta": delta,
                       "applied_delta": typed_unit._get_energy() - before},
               state_change={"field": "energy", "before": before, "after": typed_unit._get_energy()},
               caused_by=caused_by)


def start_turn_fast(battle, unit_id):
    cdef FastUnitState typed_unit
    typed_unit = <FastUnitState>_map_at(battle.units, unit_id)
    typed_unit = _map_get(battle.units, unit_id)
    if not (battle.active_actor_id is None and typed_unit and typed_unit.alive
            and typed_unit.action_progress.numerator >= typed_unit.action_progress.denominator):
        ready = _dispatch_extra_ready_turns(battle)
        if unit_id not in ready:
            raise ValueError(f"{unit_id} is not ready; ready units: {ready}")
    typed_unit = _map_at(battle.units, unit_id)
    _increment_battle_turn(battle)
    _dispatch_extra__tick_marks(battle, typed_unit)
    _dispatch_extra__tick_bleed(battle, typed_unit)
    if typed_unit.alive:
        _dispatch_extra__tick_radiant_glow(battle, typed_unit)
    if not typed_unit.alive:
        _shift_progress_ratio(typed_unit, -1, 1)
        _emit_native(battle, "turn.ended", "status.bleed", unit_id, unit_id,
                   ["domain.turn_order", "trigger.turn_start"],
                   amount={"skipped": 1, "reason": "defeated_by_dot"})
        return False
    if typed_unit._core.character_code == _CHAR_ANGEL and "angel.hydration" not in typed_unit.spec.disabled_mechanics:
        tuning = engine.CHARACTER_TUNING["angel"]
        percent = tuning["empowered_hydration"] if typed_unit.empowered_hydration_turns else tuning["hydration"]
        amount = engine.round_ratio(typed_unit.base_hp * percent, 100)
        _dispatch_extra_heal_flat(battle, unit_id, amount, unit_id, "angel.hydration")
        if typed_unit.empowered_hydration_turns:
            typed_unit.empowered_hydration_turns -= 1
            _emit_native(battle, "status.ticked", "angel.hydration.empowered", unit_id, unit_id,
                       ["domain.status", "effect.buff", "trigger.turn_start"],
                       amount={"remaining": typed_unit.empowered_hydration_turns, "unit": "angel_turns"})
            if not typed_unit.empowered_hydration_turns:
                _emit_native(battle, "status.expired", "angel.hydration.empowered", unit_id, unit_id,
                           ["domain.status", "effect.buff"], amount={"reason": "duration_elapsed"})
    if (_standard_battle(battle) and battle.minimal_events and battle.compact_events
            and type(battle._event_log) is NativeEventLog
            and -1152921504606846976 < typed_unit._status.stunned_turns != 0):
        typed_unit._status.stunned_turns -= 1
        _shift_progress_ratio(typed_unit, -1, 1)
        _omit_native(battle)  # status.ticked
        _omit_native(battle)  # turn.ended
        if not typed_unit._status.stunned_turns:
            _omit_native(battle)  # status.expired
            typed_unit.stun_instance_id = None
        _dispatch_extra__end_blood_effects(battle, typed_unit)
        _dispatch_extra__end_slow(battle, typed_unit)
        return False
    if typed_unit.stunned_turns:
        before = typed_unit.stunned_turns
        typed_unit.stunned_turns -= 1
        _shift_progress_ratio(typed_unit, -1, 1)
        _emit_native(battle, "status.ticked", "status.stun", unit_id, unit_id,
                   ["domain.status", "effect.debuff", "effect.control", "trigger.turn_start"],
                   amount={"remaining": typed_unit.stunned_turns, "unit": "target_turns"},
                   state_change={"field": "stunned_turns", "before": before,
                                 "after": typed_unit.stunned_turns},
                   duration={"value": before, "unit": "target_turns",
                             "tick_at": "turn_start", "remaining": typed_unit.stunned_turns},
                   effect_instance_id=typed_unit.stun_instance_id)
        _emit_native(battle, "turn.ended", "status.stun", unit_id, unit_id,
                   ["domain.turn_order", "effect.debuff", "effect.control", "trigger.turn_start"],
                   amount={"skipped": 1, "stun_remaining": typed_unit.stunned_turns},
                   state_change={"field": "action_progress", "before": "1/1",
                                 "after": f"{typed_unit.action_progress.numerator}/{typed_unit.action_progress.denominator}"})
        if typed_unit.stunned_turns == 0:
            _emit_native(battle, "status.expired", "status.stun", unit_id, unit_id,
                       ["domain.status", "effect.debuff", "effect.control"],
                       amount={"reason": "duration_elapsed"},
                       duration={"value": before, "unit": "target_turns", "remaining": 0},
                       effect_instance_id=typed_unit.stun_instance_id)
            typed_unit.stun_instance_id = None
        _dispatch_extra__end_blood_effects(battle, typed_unit)
        _dispatch_extra__end_slow(battle, typed_unit)
        return False
    battle.active_actor_id = unit_id
    if battle.minimal_events and battle.compact_events:
        turn_started_id = _omit_native(battle)
    else:
        turn_started_id = _emit_native(battle,
            "turn.started", "system.turn", unit_id, unit_id,
            ["domain.turn_order", "trigger.turn_start"],
            amount={"action_progress": f"{typed_unit.action_progress.numerator}/{typed_unit.action_progress.denominator}"})
    if typed_unit._core.character_code == _CHAR_LUNA and typed_unit.meteor_shower_charges > 0:
        _dispatch_extra__launch_meteor_shower_attack(battle,
            typed_unit, caused_by=[event_id for event_id in
                             (typed_unit.meteor_shower_instance_id, turn_started_id)
                             if event_id is not None])
    return True


cpdef object end_turn_fast(battle):
    cdef FastUnitState typed_unit
    typed_unit = <FastUnitState>_map_at(battle.units, battle.active_actor_id)
    if battle.active_actor_id is None:
        raise ValueError("No active turn")
    unit_id = battle.active_actor_id
    typed_unit = _map_at(battle.units, unit_id)
    before = typed_unit.action_progress
    _shift_progress_ratio(typed_unit, -1, 1)
    _dispatch_extra__end_blood_effects(battle, typed_unit)
    _dispatch_extra__end_slow(battle, typed_unit)
    battle.active_actor_id = None
    if battle.minimal_events and battle.compact_events:
        _omit_native(battle)
        return
    _emit_native(battle, "turn.ended", "system.turn", unit_id, unit_id,
               ["domain.turn_order", "trigger.turn_end"],
               amount={"progress_spent": "1/1"},
               state_change={"field": "action_progress",
                             "before": f"{before.numerator}/{before.denominator}",
                             "after": f"{typed_unit.action_progress.numerator}/{typed_unit.action_progress.denominator}"})


def available_actions_fast(battle, actor_id):
    cdef FastUnitState typed_unit
    typed_unit = <FastUnitState>_map_at(battle.units, actor_id)
    typed_unit = _map_at(battle.units, actor_id)
    if not typed_unit.alive or typed_unit.stunned_turns:
        return []
    actions: list[dict[str, Any]] = []
    if battle.active_actor_id == actor_id:
        if not (typed_unit._core.character_code == _CHAR_SHADE and typed_unit.desolated_prison_turns):
            actions.append({"action": "basic", "targets": _dispatch_living_ids(battle, _dispatch_extra__opposing_side(battle, typed_unit))})
        if typed_unit._core.character_code == _CHAR_SHADE:
            if typed_unit.desolated_prison_turns or battle.skill_points >= 1:
                actions.append({"action": "eclipse", "skill_point_cost": 0 if typed_unit.desolated_prison_turns else 1})
        elif typed_unit._core.character_code == _CHAR_SOUL and battle.skill_points >= 1 and typed_unit.enhance_stacks < 5:
            actions.append({"action": "enhance", "skill_point_cost": 1,
                            "consumes_turn": False})
        elif typed_unit._core.character_code == _CHAR_DAWN and battle.skill_points >= 1:
            targets = [uid for uid in _dispatch_living_ids(battle, "ally") if uid != actor_id]
            if targets:
                actions.append({"action": "sponsor", "skill_point_cost": 1, "targets": targets})
        elif typed_unit._core.character_code == _CHAR_DYLAN and battle.skill_points >= 1:
            actions.append({"action": "first_strike", "skill_point_cost": 1,
                            "targets": _dispatch_living_ids(battle, "enemy")})
        elif typed_unit._core.character_code == _CHAR_LUNA and battle.skill_points >= 1:
            actions.append({"action": "exposed", "skill_point_cost": 1,
                            "targets": _dispatch_living_ids(battle, "enemy")})
        elif typed_unit._core.character_code == _CHAR_LILY and battle.skill_points >= 1:
            actions.append({"action": "arcane_acid", "skill_point_cost": 1,
                            "targets": _dispatch_living_ids(battle, "enemy")})
        elif typed_unit._core.character_code == _CHAR_TSUNADE and battle.skill_points >= 1:
            actions.append({"action": "body_slam", "skill_point_cost": 1,
                            "targets": _dispatch_living_ids(battle, "enemy")})
        elif typed_unit._core.character_code == _CHAR_LOGAN and battle.skill_points >= 1 and _dispatch_extra__can_blood_shield(battle, typed_unit):
            actions.append({"action": "blood_shield", "skill_point_cost": 1,
                            "hp_cost": engine.round_ratio(typed_unit.base_hp, 5)})
        elif typed_unit._core.character_code == _CHAR_AURORA and (typed_unit.cosmic_veil_stacks or battle.skill_points >= 1):
            actions.append({"action": "radiant_glow", "skill_point_cost": 0 if typed_unit.cosmic_veil_stacks else 1,
                            "targets": _dispatch_living_ids(battle, "enemy")})
        elif typed_unit._core.character_code == _CHAR_ANGEL and battle.skill_points >= 1:
            actions.append({"action": "tidal_wave", "skill_point_cost": 1,
                            "mode": typed_unit.tidal_wave_mode + 1,
                            "targets": _dispatch_living_ids(battle, "enemy")})
    if typed_unit._get_energy() >= typed_unit.spec.ultimate_cost:
        if typed_unit._core.character_code == _CHAR_SHADE:
            actions.append({"action": "desolated_prison"})
        elif typed_unit._core.character_code == _CHAR_SOUL:
            actions.append({"action": "lethal_slash", "targets": _dispatch_living_ids(battle, "enemy")})
        elif typed_unit._core.character_code == _CHAR_DAWN:
            targets = [uid for uid in _dispatch_living_ids(battle, "ally") if uid != actor_id]
            if targets:
                actions.append({"action": "investment_ultimate", "targets": targets})
        elif typed_unit._core.character_code == _CHAR_DYLAN:
            actions.append({"action": "ambush", "targets": _dispatch_living_ids(battle, "enemy")})
        elif typed_unit._core.character_code == _CHAR_LUNA:
            actions.append({"action": "meteor_shower",
                            "targets": _dispatch_living_ids(battle, "enemy")})
        elif typed_unit._core.character_code == _CHAR_LILY:
            actions.append({"action": "primordial_energy", "targets": _dispatch_living_ids(battle, "enemy")})
        elif typed_unit._core.character_code == _CHAR_TSUNADE:
            actions.append({"action": "thrash", "targets": _dispatch_living_ids(battle, "enemy")})
        elif typed_unit._core.character_code == _CHAR_LOGAN:
            actions.append({"action": "blood_thirst",
                            "targets": _dispatch_living_ids(battle, "enemy")})
        elif typed_unit._core.character_code == _CHAR_AURORA:
            actions.append({"action": "prismatic_field"})
        elif typed_unit._core.character_code == _CHAR_ANGEL:
            actions.append({"action": "monsoon_spring", "targets": [
                uid for uid in _dispatch_living_ids(battle, "ally") if uid != actor_id]})
    return actions


cdef void _act_code_native(object battle, FastUnitState typed_unit, object actor_id, int action_code, object action, object target_id) except *:
    if battle.active_actor_id != actor_id:
        raise ValueError("This action requires the actor's active turn")
    if not typed_unit.alive or typed_unit.stunned_turns:
        raise ValueError("A downed or stunned unit cannot act")
    if action_code == _ACT_BASIC:
        if typed_unit._core.character_code == _CHAR_SHADE and typed_unit.desolated_prison_turns:
            raise ValueError("Shade cannot use a regular Basic while Desolated Prison is active")
        if typed_unit.side == "enemy":
            target_id = _dispatch_extra_resolve_taunt(battle, actor_id, target_id)
        _dispatch_basic(battle, typed_unit, target_id)
        _dispatch_end_turn(battle)
    elif action_code == _ACT_ECLIPSE and typed_unit._core.character_code == _CHAR_SHADE:
        _dispatch_extra__shade_eclipse(battle, typed_unit)
        _dispatch_end_turn(battle)
    elif action_code == _ACT_ENHANCE and typed_unit._core.character_code == _CHAR_SOUL:
        _dispatch_extra__enhance(battle, typed_unit)
    elif action_code == _ACT_SPONSOR and typed_unit._core.character_code == _CHAR_DAWN:
        if target_id is None:
            raise ValueError("Sponsor requires an ally target")
        _dispatch_extra__sponsor(battle, typed_unit, target_id)
        _dispatch_end_turn(battle)
    elif action_code == _ACT_FIRST_STRIKE and typed_unit._core.character_code == _CHAR_DYLAN:
        if target_id is None:
            raise ValueError("First Strike requires an enemy target")
        _dispatch_extra__first_strike(battle, typed_unit, target_id)
        _dispatch_end_turn(battle)
    elif action_code == _ACT_EXPOSED and typed_unit._core.character_code == _CHAR_LUNA:
        _dispatch_extra__luna_exposed(battle, typed_unit)
        _dispatch_end_turn(battle)
    elif action_code == _ACT_ARCANE_ACID and typed_unit._core.character_code == _CHAR_LILY:
        _dispatch_extra__arcane_acid(battle, typed_unit)
        _dispatch_end_turn(battle)
    elif action_code == _ACT_BODY_SLAM and typed_unit._core.character_code == _CHAR_TSUNADE:
        _dispatch_extra__body_slam(battle, typed_unit, target_id)
        _dispatch_end_turn(battle)
    elif action_code == _ACT_BLOOD_SHIELD and typed_unit._core.character_code == _CHAR_LOGAN:
        _dispatch_extra__blood_shield(battle, typed_unit)
        _dispatch_end_turn(battle)
    elif action_code == _ACT_RADIANT_GLOW and typed_unit._core.character_code == _CHAR_AURORA:
        _dispatch_extra__radiant_glow(battle, typed_unit)
        _dispatch_end_turn(battle)
    elif action_code == _ACT_TIDAL_WAVE and typed_unit._core.character_code == _CHAR_ANGEL:
        _dispatch_extra__tidal_wave(battle, typed_unit, target_id)
        _dispatch_end_turn(battle)
    else:
        raise ValueError(f"Unknown or unavailable action: {action}")


cpdef object act_fast(battle, actor_id, action, target_id=None):
    cdef int action_code
    cdef FastUnitState typed_unit
    typed_unit = <FastUnitState>_map_at(battle.units, actor_id)
    action_code = _ACTION_CODES.get(action, _ACT_UNKNOWN)
    typed_unit = _map_at(battle.units, actor_id)
    if action in {"lethal_slash", "investment_ultimate", "ambush", "meteor_shower", "blood_thirst", "thrash", "primordial_energy", "monsoon_spring", "prismatic_field", "desolated_prison"}:
        expected = {"soul": "lethal_slash", "dawn": "investment_ultimate",
                    "dylan": "ambush", "luna": "meteor_shower",
                    "logan": "blood_thirst", "tsunade": "thrash", "lily": "primordial_energy",
                    "angel": "monsoon_spring", "aurora": "prismatic_field",
                    "shade": "desolated_prison"}.get(typed_unit.character)
        if action != expected:
            raise ValueError("Ultimate does not belong to this unit")
        _dispatch_ultimate(battle, typed_unit, target_id)
        return
    _act_code_native(battle, typed_unit, actor_id, action_code, action, target_id)


cpdef object rune_rune_strength_fast(battle, FastUnitState actor, name):
    cdef FastUnitState typed_unit
    typed_unit = <FastUnitState>actor
    return typed_unit.spec._rune_strengths.get(name, 0)


cpdef object rune_rune_value_fast(battle, FastUnitState actor, name, field):
    cdef FastUnitState typed_unit
    typed_unit = <FastUnitState>actor
    strength = _dispatch_extra__rune_strength(battle, typed_unit, name)
    value = rune_module.RUNE_TUNING[name][field]
    return rune_module._scaled_rune_value(value, strength, field in rune_module._PERCENT_FIELDS)


cpdef object rune_rune_cooldown_fast(battle, actor, name, caused_by=None):
    cdef FastUnitState typed_unit
    typed_unit = <FastUnitState>actor
    uid = typed_unit.unit_id
    turns = rune_module.COOLDOWNS[name]
    battle.rune_ready_at[uid][name] = battle.rune_turns[uid] + turns + 1
    _emit_native(battle, "resource.changed", f"rune.{name}", uid, uid,
               ["domain.resource", "trigger.reaction"],
               amount={"resource": "rune_cooldown", "set": name,
                       "strength": _dispatch_extra__rune_strength(battle, typed_unit, name),
                       "turns": turns, "ready_at_owner_turn": battle.rune_ready_at[uid][name]},
               caused_by=caused_by)


def rune_start_turn_fast(battle, unit_id):
    cdef FastUnitState typed_unit
    typed_unit = <FastUnitState>_map_at(battle.units, unit_id)
    typed_unit = _map_get(battle.units, unit_id)
    if not (battle.active_actor_id is None and typed_unit and typed_unit.alive
            and typed_unit.action_progress.numerator >= typed_unit.action_progress.denominator):
        if unit_id not in _dispatch_extra_ready_turns(battle):
            return super(engine.RuneCombatMixin, battle).start_turn(unit_id)
    battle.rune_turns[unit_id] += 1
    for name, ready_at in list(battle.rune_ready_at[unit_id].items()):
        if ready_at == battle.rune_turns[unit_id]:
            _emit_native(battle, "resource.changed", f"rune.{name}", unit_id, unit_id,
                       ["domain.resource", "trigger.turn_start"],
                       amount={"resource": "rune_cooldown", "set": name,
                               "turns": 0, "ready": True})
    started = (start_turn_fast(battle, unit_id) if _standard_battle(battle) else super(engine.RuneCombatMixin, battle).start_turn(unit_id))
    if not started:
        _dispatch_extra__expire_dark_matter_immunity(battle, unit_id)
    return started


cpdef object rune_end_turn_fast(battle):
    cdef FastUnitState typed_unit
    typed_unit = <FastUnitState>_map_at(battle.units, battle.active_actor_id)
    unit_id = battle.active_actor_id
    result = (end_turn_fast(battle) if _standard_battle(battle) else super(engine.RuneCombatMixin, battle).end_turn())
    _dispatch_extra__expire_dark_matter_immunity(battle, unit_id)
    return result


cdef object _rune_after_action(object battle, object actor_id, object action, Py_ssize_t first_event, object result):
    cdef FastUnitState typed_unit
    typed_unit = _map_at(battle.units, actor_id)
    if action not in rune_module.ETERNAL_SUN_ACTIONS or not typed_unit.spec.rune_set_strengths:
        return result
    stacks = battle.amplify_pending.get(actor_id, 0)
    amplify = (typed_unit.alive and _dispatch_extra__rune_ready(battle, typed_unit, "amplify")
               and stacks < rune_module.RUNE_TUNING["amplify"]["max_stacks"])
    eternal_sun = _dispatch_extra__rune_ready(battle, typed_unit, "eternal_sun")
    if not amplify and not eternal_sun:
        return result
    cause = _find_action_event(battle._event_log, first_event, actor_id, None)
    if amplify:
        battle.amplify_pending[actor_id] = stacks + 1
        _dispatch_extra_apply_basic_amplification(battle, actor_id, _dispatch_extra__rune_value(battle, typed_unit, "amplify", "basic_amplification"),
                                       actor_id, mechanic_id="rune.amplify",
                                       caused_by=[cause] if cause else [])
    if eternal_sun:
        causes = [cause] if cause else []
        _dispatch_change_energy(battle, typed_unit, _dispatch_extra__rune_value(battle, typed_unit, "eternal_sun", "energy"),
                            "rune.eternal_sun", caused_by=causes)
        _dispatch_extra__rune_cooldown(battle, typed_unit, "eternal_sun", causes)
    return result


cpdef object rune_act_fast(battle, actor_id, action, target_id=None):
    cdef FastUnitState typed_unit
    typed_unit = <FastUnitState>_map_at(battle.units, actor_id)
    first_event = len(battle._event_log)
    # Standard battles inherit the core action dispatcher unchanged.
    if _standard_battle(battle):
        result = act_fast(battle, actor_id, action, target_id)
    else:
        result = super(engine.RuneCombatMixin, battle).act(actor_id, action, target_id)
    return _rune_after_action(battle, actor_id, action, first_event, result)


cdef void _policy_rune_action(object battle, FastUnitState actor, object uid, int code, object action, object target) except *:
    cdef Py_ssize_t first_event = len(battle._event_log)
    _act_code_native(battle, actor, uid, code, action, target)
    _rune_after_action(battle, uid, action, first_event, None)

cpdef object rune_rune_recycle_fast(battle, actor):
    cdef FastUnitState typed_unit
    typed_unit = <FastUnitState>actor
    if not typed_unit.spec.rune_set_strengths or not _dispatch_extra__rune_ready(battle, typed_unit, "recycle"):
        return
    points = _dispatch_extra__rune_value(battle, typed_unit, "recycle", "skill_points")
    before = battle.skill_points
    _dispatch_change_sp(battle, points, "rune.recycle", typed_unit.unit_id)
    if battle.skill_points > before:
        _dispatch_extra__rune_cooldown(battle, typed_unit, "recycle")


def rune_basic_fast(battle, actor, target_id, *, caused_by=None):
    cdef FastUnitState typed_unit
    typed_unit = <FastUnitState>actor
    if not typed_unit.spec.rune_set_strengths and not battle.amplify_pending.get(typed_unit.unit_id, 0):
        return (basic_fast(battle, typed_unit, target_id, caused_by=caused_by) if _standard_battle(battle) else super(engine.RuneCombatMixin, battle)._basic(typed_unit, target_id, caused_by=caused_by))
    stacks = battle.amplify_pending.get(typed_unit.unit_id, 0)
    start = len(battle._event_log)
    result = (basic_fast(battle, typed_unit, target_id, caused_by=caused_by) if _standard_battle(battle) else super(engine.RuneCombatMixin, battle)._basic(typed_unit, target_id, caused_by=caused_by))
    if typed_unit.alive and _dispatch_extra__rune_ready(battle, typed_unit, "thorns"):
        from two_tone import round_ratio
        cause = _find_action_event(battle._event_log, start, typed_unit.unit_id, ".basic_attack")
        if cause:
            percent = _dispatch_extra__rune_value(battle, typed_unit, "thorns", "shield")
            shield = round_ratio(typed_unit.base_hp * percent, 100)
            _dispatch_extra_grant_shield(battle, typed_unit.unit_id, shield, typed_unit.unit_id,
                              caused_by=[cause], mechanic_id="rune.thorns")
            _dispatch_extra__rune_cooldown(battle, typed_unit, "thorns", [cause])
    if stacks and _has_basic_damage(battle._event_log, start, typed_unit.unit_id):
        battle.amplify_pending.pop(typed_unit.unit_id, None)
        _dispatch_extra__rune_cooldown(battle, typed_unit, "amplify")
    elif stacks and typed_unit.alive:
        # Restore the consumed Rune bonus if the Basic dealt no damage.
        _dispatch_extra_apply_basic_amplification(battle, typed_unit.unit_id,
                                       stacks * _dispatch_extra__rune_value(battle, typed_unit, "amplify", "basic_amplification"),
                                       typed_unit.unit_id, mechanic_id="rune.amplify")
    return result


cpdef object rune_on_attack_received_fast(battle, attacker, defender, damage_event_id, hp_lost, shield_absorbed):
    cdef FastUnitState typed_unit
    typed_unit = <FastUnitState>attacker
    (on_attack_received_fast(battle, typed_unit, defender, damage_event_id, hp_lost, shield_absorbed) if _standard_battle(battle) else super(engine.RuneCombatMixin, battle)._on_attack_received(typed_unit, defender, damage_event_id, hp_lost, shield_absorbed))
    strength = _dispatch_extra__rune_strength(battle, defender, "thorns")
    if (strength not in (50, 100) or "rune.thorns" in defender.spec.disabled_mechanics
            or shield_absorbed <= 0 or not typed_unit.alive or typed_unit is defender):
        return
    from two_tone import round_ratio
    percent = _dispatch_extra__rune_value(battle, defender, "thorns", "reflect")
    amount = round_ratio(shield_absorbed * percent, 100)
    if not amount:
        return
    reaction = _emit_native(battle,
        "action.resolved", "rune.thorns", defender.spec.unit_id, typed_unit.unit_id,
        ["trigger.reaction", "effect.reflect", "damage.true"],
        amount={"shield_absorbed": shield_absorbed, "reflect_percent": percent,
                "strength": strength, "requested": amount},
        caused_by=[damage_event_id])
    lost = _dispatch_extra__fixed_hp_damage(battle, typed_unit, amount, defender.spec.unit_id, "rune.thorns.reflect",
                                 caused_by=[reaction], amount_extra=None, distributed=False, reaction=True)
    _dispatch_extra__siphon(battle, defender, lost, reaction)


cpdef object rune_enhance_fast(battle, actor):
    cdef FastUnitState typed_unit
    typed_unit = <FastUnitState>actor
    result = (enhance_fast(battle, typed_unit) if _standard_battle(battle) else super(engine.RuneCombatMixin, battle)._enhance(typed_unit))
    _dispatch_extra__rune_recycle(battle, typed_unit)
    return result


cpdef object rune_radiant_glow_fast(battle, actor):
    cdef FastUnitState typed_unit
    typed_unit = <FastUnitState>actor
    result = (radiant_glow_fast(battle, typed_unit) if _standard_battle(battle) else super(engine.RuneCombatMixin, battle)._radiant_glow(typed_unit))
    _dispatch_extra__rune_recycle(battle, typed_unit)
    return result


cpdef object rune_tidal_wave_fast(battle, actor, target_id):
    cdef FastUnitState typed_unit
    typed_unit = <FastUnitState>actor
    result = (tidal_wave_fast(battle, typed_unit, target_id) if _standard_battle(battle) else super(engine.RuneCombatMixin, battle)._tidal_wave(typed_unit, target_id))
    _dispatch_extra__rune_recycle(battle, typed_unit)
    return result


def rune_sponsor_fast(battle, actor, target_id):
    cdef FastUnitState typed_unit
    typed_unit = <FastUnitState>actor
    result = (sponsor_fast(battle, typed_unit, target_id) if _standard_battle(battle) else super(engine.RuneCombatMixin, battle)._sponsor(typed_unit, target_id))
    _dispatch_extra__rune_recycle(battle, typed_unit)
    if target_id != typed_unit.unit_id and _dispatch_extra__rune_ready(battle, typed_unit, "unity"):
        percent = _dispatch_extra__rune_value(battle, typed_unit, "unity", "advance")
        events = [_dispatch_extra__rune_progress(battle, typed_unit, _map_at(battle.units, uid), "unity", percent, 1)
                  for uid in _dispatch_living_ids(battle, typed_unit.side)]
        _dispatch_extra__rune_cooldown(battle, typed_unit, "unity", events)
    return result


cpdef object rune_first_strike_fast(battle, actor, target_id):
    cdef FastUnitState typed_unit
    typed_unit = <FastUnitState>actor
    result = (first_strike_fast(battle, typed_unit, target_id) if _standard_battle(battle) else super(engine.RuneCombatMixin, battle)._first_strike(typed_unit, target_id))
    _dispatch_extra__rune_recycle(battle, typed_unit)
    return result


cpdef object rune_luna_exposed_fast(battle, actor):
    cdef FastUnitState typed_unit
    typed_unit = <FastUnitState>actor
    result = (luna_exposed_fast(battle, typed_unit) if _standard_battle(battle) else super(engine.RuneCombatMixin, battle)._luna_exposed(typed_unit))
    _dispatch_extra__rune_recycle(battle, typed_unit)
    return result


cpdef object rune_arcane_acid_fast(battle, actor):
    cdef FastUnitState typed_unit
    typed_unit = <FastUnitState>actor
    result = (arcane_acid_fast(battle, typed_unit) if _standard_battle(battle) else super(engine.RuneCombatMixin, battle)._arcane_acid(typed_unit))
    _dispatch_extra__rune_recycle(battle, typed_unit)
    return result


cpdef object rune_body_slam_fast(battle, actor, target_id):
    cdef FastUnitState typed_unit
    typed_unit = <FastUnitState>actor
    result = (body_slam_fast(battle, typed_unit, target_id) if _standard_battle(battle) else super(engine.RuneCombatMixin, battle)._body_slam(typed_unit, target_id))
    _dispatch_extra__rune_recycle(battle, typed_unit)
    return result


def rune_blood_shield_fast(battle, actor):
    cdef FastUnitState typed_unit
    typed_unit = <FastUnitState>actor
    result = (blood_shield_fast(battle, typed_unit) if _standard_battle(battle) else super(engine.RuneCombatMixin, battle)._blood_shield(typed_unit))
    _dispatch_extra__rune_recycle(battle, typed_unit)
    if not _dispatch_extra__rune_ready(battle, typed_unit, "unity"):
        return result
    other_allies = [uid for uid in _dispatch_living_ids(battle, typed_unit.side)
                    if uid != typed_unit.unit_id]
    if other_allies:
        percent = _dispatch_extra__rune_value(battle, typed_unit, "unity", "advance")
        events = [_dispatch_extra__rune_progress(battle, typed_unit, _map_at(battle.units, uid), "unity", percent, 1)
                  for uid in _dispatch_living_ids(battle, typed_unit.side)]
        _dispatch_extra__rune_cooldown(battle, typed_unit, "unity", events)
    return result


cdef object _rune_attack_native(object battle, FastUnitState unit, object targets,
                                object damage_type, object quarters, object mechanic_id,
                                object distribution, object shape, bint follow_up,
                                object echo_percent, object echo_source, object increase,
                                object sources, object caused_by):
    cdef bint active = (mechanic_id in {"dylan.first_strike", "luna.exposed", "tsunade.body_slam",
                                        "lily.arcane_acid", "angel.tidal_wave"}
                        and _dispatch_extra__rune_ready(battle, unit, "aftermath"))
    cdef object action
    if active:
        echo_percent = _dispatch_extra__rune_value(battle, unit, "aftermath", "echo")
        echo_source = unit.unit_id
    action = attack_fast(battle, unit, targets, damage_type, quarters, mechanic_id,
                         distribution, shape, follow_up, echo_percent, echo_source,
                         increase, sources, caused_by)
    if active:
        _dispatch_extra__rune_cooldown(battle, unit, "aftermath", [action])
    return action


def rune_attack_fast(battle, actor, target_ids, damage_type, multiplier_quarters, *, mechanic_id, **kwargs):
    cdef FastUnitState typed_unit
    typed_unit = <FastUnitState>actor
    active = (mechanic_id in {"dylan.first_strike", "luna.exposed", "tsunade.body_slam", "lily.arcane_acid", "angel.tidal_wave"}
              and _dispatch_extra__rune_ready(battle, typed_unit, "aftermath"))
    if active:
        kwargs["echo_percent"] = _dispatch_extra__rune_value(battle, typed_unit, "aftermath", "echo")
        kwargs["echo_source_id"] = typed_unit.unit_id
    result = (attack_fast(battle, typed_unit, target_ids, damage_type, multiplier_quarters,
                             mechanic_id=mechanic_id, **kwargs) if _standard_battle(battle) else super(engine.RuneCombatMixin, battle)._attack(typed_unit, target_ids, damage_type, multiplier_quarters,
                             mechanic_id=mechanic_id, **kwargs))
    if active:
        _dispatch_extra__rune_cooldown(battle, typed_unit, "aftermath", [result])
    return result


def rune_ultimate_fast(battle, actor, target_id):
    cdef FastUnitState typed_unit
    typed_unit = <FastUnitState>actor
    result = (ultimate_fast(battle, typed_unit, target_id) if _standard_battle(battle) else super(engine.RuneCombatMixin, battle)._ultimate(typed_unit, target_id))
    if typed_unit.spec.rune_set_strengths and _dispatch_extra__rune_ready(battle, typed_unit, "dark_matter"):
        enemies = _dispatch_living_ids(battle, _dispatch_extra__opposing_side(battle, typed_unit))
        percent = rune_module.dark_matter_delay(len(enemies), _dispatch_extra__rune_strength(battle, typed_unit, "dark_matter"))
        for uid in enemies:
            if uid in battle.dark_matter_immunity:
                continue
            event = _dispatch_extra__rune_progress(battle, typed_unit, _map_at(battle.units, uid), "dark_matter", percent, -1)
            battle.dark_matter_immunity[uid] = battle.rune_turns[uid]
            _emit_native(battle, "status.applied", "rune.dark_matter.immunity",
                       typed_unit.unit_id, uid, ["domain.status", "effect.dark_matter_immunity"],
                       amount={"turns": rune_module.RUNE_TUNING["dark_matter"]["immunity_turns"]},
                       duration={"value": rune_module.RUNE_TUNING["dark_matter"]["immunity_turns"], "unit": "target_turns",
                                 "remaining": rune_module.RUNE_TUNING["dark_matter"]["immunity_turns"]},
                       caused_by=[event])
    return result


def enemy_basic_fast(battle, actor, target_id, *, caused_by=None):
    cdef FastUnitState typed_unit
    typed_unit = <FastUnitState>actor
    if typed_unit._core.character_code in (_CHAR_TIGER, _CHAR_UNICORN):
        targets = _dispatch_extra__enemy_blast_targets(battle, target_id)
        _dispatch_attack(battle, typed_unit, targets, typed_unit.spec.basic_damage_type, 3,
                     mechanic_id=f"{typed_unit.character}.basic_attack",
                     distribution="full", target_shape="blast")
    else:
        (rune_basic_fast(battle, typed_unit, target_id, caused_by=caused_by) if _standard_battle(battle) else super(enemy_module.Phase1Battle, battle)._basic(typed_unit, target_id, caused_by=caused_by))


def enemy_enemy_special_fast(battle, actor, target_id):
    cdef FastUnitState typed_unit
    typed_unit = <FastUnitState>actor
    kind = typed_unit.character
    target_id = _dispatch_extra_resolve_taunt(battle, typed_unit.unit_id, target_id, "blast")
    targets = _dispatch_extra__enemy_blast_targets(battle, target_id)
    damage_type = "magical" if kind == "unicorn" else "physical"
    start = len(battle._event_log) if kind == "unicorn" else None
    action = _dispatch_attack(battle, typed_unit, targets, damage_type, 4,
                          mechanic_id=f"{kind}.special_attack",
                          distribution="full", target_shape="blast")
    if kind == "tiger" and typed_unit.alive:
        _dispatch_extra_apply_attack_boost(battle, typed_unit.unit_id, 10, typed_unit.unit_id, maximum_stacks=5)
    elif kind == "unicorn":
        # Heal is based on actual HP removed across all targets.
        damage = sum(e["amount"]["applied"] for e in battle._event_log[start:]
                     if e["event_type"] == "health.damage" and
                     e["mechanic_id"] == "unicorn.special_attack")
        _dispatch_extra_heal_flat(battle, typed_unit.unit_id, enemy_module.round_value(Fraction(damage * 20, 100)),
                       typed_unit.unit_id, "unicorn.special_attack", caused_by=[action])
    elif kind == "bear":
        for uid in targets:
            _dispatch_extra_apply_bleed(battle, uid, typed_unit.unit_id, maximum_stacks=2)


cpdef object enemy_enemy_ultimate_fast(battle, actor):
    cdef FastUnitState typed_unit
    typed_unit = <FastUnitState>actor
    if typed_unit._core.character_code != _CHAR_BEAR:
        raise ValueError("Only Bear has a Phase 1 Ultimate")
    targets = _dispatch_living_ids(battle, "ally")
    if not targets:
        return
    action = _dispatch_attack(battle, typed_unit, targets, "physical", 7,
                          mechanic_id="bear.ultimate_attack",
                          distribution="full", target_shape="aoe")
    _dispatch_extra_apply_recoil(battle, typed_unit.unit_id, 10, typed_unit.unit_id, caused_by=[action])


cpdef object enemy_change_energy_fast(battle, unit, delta, mechanic_id, actor_id=None, caused_by=None):
    cdef FastUnitState typed_unit
    typed_unit = <FastUnitState>unit
    if typed_unit.side == "enemy":
        before = typed_unit._get_energy()
        _emit_native(battle, "resource.change_suppressed", mechanic_id,
                   actor_id or typed_unit.unit_id, typed_unit.unit_id,
                   ["domain.resource", "target.enemy"],
                   amount={"resource": "ultimate_energy",
                           "requested_delta": delta, "applied_delta": 0,
                           "reason": "enemies_do_not_use_energy"},
                   state_change={"field": "energy", "before": before,
                                 "after": before})
        return
    (change_energy_fast(battle, typed_unit, delta, mechanic_id, actor_id, caused_by=caused_by) if _standard_battle(battle) else super(enemy_module.Phase1Battle, battle)._change_energy(typed_unit, delta, mechanic_id, actor_id, caused_by=caused_by))


cdef object _enemy_attack_reactions(object battle, FastUnitState typed_unit, object target_ids, object action_id):
    if typed_unit.side != "enemy":
        return action_id

    for target_id in target_ids:
        target = _map_at(battle.units, target_id)
        if typed_unit._core.character_code == _CHAR_MONKEY:
            roll_event = _dispatch_extra__passive_roll(battle, typed_unit, target, "monkey.banana_peel",
                                            action_id, chance=15)
            roll = battle._event_log[-1]["amount"]["roll"]
            if roll <= 15:
                if not target.alive:
                    _emit_native(battle,
                        "status.application_skipped", "monkey.banana_peel",
                        typed_unit.unit_id, target_id,
                        ["domain.status", "effect.debuff", "effect.control"],
                        amount={"reason": "target_no_longer_living",
                                "duration": 1, "unit": "target_turns"},
                        caused_by=[roll_event])
                elif target.stunned_turns:
                    _emit_native(battle,
                        "status.application_skipped", "monkey.banana_peel",
                        typed_unit.unit_id, target_id,
                        ["domain.status", "effect.debuff", "effect.control"],
                        amount={"reason": "target_already_stunned",
                                "duration": 1, "unit": "target_turns"},
                        caused_by=[roll_event])
                else:
                    _dispatch_extra__apply_passive_stun(battle, typed_unit, target, roll_event)
        elif typed_unit._core.character_code == _CHAR_GOBLIN and typed_unit.alive:
            roll_event = _dispatch_extra__passive_roll(battle, typed_unit, target, "goblin.pursuit",
                                            action_id, chance=25)
            roll = battle._event_log[-1]["amount"]["roll"]
            if roll <= 25:
                before = typed_unit.action_progress
                _shift_progress_ratio(typed_unit, 1, 2)
                _emit_native(battle,
                    "turn.progress_changed", "goblin.pursuit",
                    typed_unit.unit_id, typed_unit.unit_id,
                    ["domain.turn_order", "effect.buff", "effect.action_advance"],
                    amount={"action_advance_percent": 50,
                            "unit": "turn_progress"},
                    state_change={"field": "action_progress",
                                  "before": _dispatch_extra__fraction_text(battle, before),
                                  "after": _dispatch_extra__fraction_text(battle, typed_unit.action_progress)},
                    caused_by=[roll_event])
        elif typed_unit._core.character_code == _CHAR_SLIME:
            if target.alive:
                _dispatch_extra_apply_vulnerability(battle,
                    target_id, 20, 2, typed_unit.unit_id,
                    caused_by=[action_id], mechanic_id="slime.residue")
            else:
                _emit_native(battle,
                    "status.application_skipped", "slime.residue",
                    typed_unit.unit_id, target_id,
                    ["domain.status", "effect.debuff"],
                    amount={"reason": "target_no_longer_living",
                            "vulnerability_percent": 20,
                            "duration": 2, "unit": "target_turns"},
                    caused_by=[action_id])
    return action_id


def enemy_attack_fast(battle, actor, target_ids, damage_type, multiplier_quarters, *, mechanic_id, distribution, target_shape=None, trigger_follow_up=True, caused_by=None):
    cdef FastUnitState typed_unit
    typed_unit = <FastUnitState>actor
    action_id = (rune_attack_fast(battle,
        typed_unit, target_ids, damage_type, multiplier_quarters,
        mechanic_id=mechanic_id, distribution=distribution,
        target_shape=target_shape, trigger_follow_up=trigger_follow_up,
        caused_by=caused_by) if _standard_battle(battle) else super(enemy_module.Phase1Battle, battle)._attack(
        typed_unit, target_ids, damage_type, multiplier_quarters,
        mechanic_id=mechanic_id, distribution=distribution,
        target_shape=target_shape, trigger_follow_up=trigger_follow_up,
        caused_by=caused_by))
    return _enemy_attack_reactions(battle, typed_unit, target_ids, action_id)


def enemy_passive_roll_fast(battle, actor, target, mechanic_id, caused_by, *, chance):
    cdef FastUnitState typed_unit
    typed_unit = <FastUnitState>actor
    roll = _randint(battle.rng, 1, 100)
    return _emit_native(battle,
        "chance.rolled", mechanic_id, typed_unit.unit_id, target.spec.unit_id,
        ["trigger.passive", "domain.random"],
        amount={"chance_percent": chance, "roll": roll,
                "range": [1, 100], "success": roll <= chance},
        caused_by=[caused_by])


cpdef object enemy_apply_passive_stun_fast(battle, actor, target, caused_by):
    cdef FastUnitState typed_unit
    typed_unit = <FastUnitState>actor
    before = target.stunned_turns
    target.stunned_turns = 1
    instance_id = _emit_native(battle,
        "status.applied", "monkey.banana_peel", typed_unit.unit_id,
        target.spec.unit_id,
        ["domain.status", "effect.debuff", "effect.control",
         "target.ally" if target.spec.side == "ally" else "target.enemy"],
        amount={"duration": 1, "unit": "target_turns"},
        state_change={"field": "stunned_turns", "before": before, "after": 1},
        caused_by=[caused_by],
        duration={"value": 1, "unit": "target_turns",
                  "tick_at": "turn_start", "remaining": 1})
    target.stun_instance_id = instance_id


def enemy_turn_fast(battle, unit_id):
    cdef FastUnitState typed_unit
    typed_unit = <FastUnitState>_map_at(battle.units, unit_id)
    """Resolve one seeded enemy turn using the tier's eligible categories."""
    if battle.outcome is not None:
        return False
    typed_unit = _map_at(battle.units, unit_id)
    kind = typed_unit.character
    if typed_unit.side != "enemy" or kind not in enemy_module._ENEMY_CATEGORIES:
        raise ValueError("No Phase 1 behavior defined for this unit")
    if not _dispatch_start_turn(battle, unit_id):
        return False
    categories, total = enemy_module._ENEMY_CATEGORIES[kind]
    draw = _randint(battle.rng, 1, total)
    boundary = 0
    selected = "basic"
    for action, weight in categories:
        boundary += weight
        if draw <= boundary:
            selected = action
            break
    if battle.minimal_events and battle.compact_events:
        _omit_native(battle)
    else:
        _emit_native(battle, "enemy.action_selected", "system.enemy_action", unit_id, None,
                     ["domain.turn_order", "domain.random"],
                     amount={"eligible_categories": [{"action": a, "weight": w} for a, w in categories],
                             "draw": draw, "draw_range": [1, total], "selected_action": selected})
    living = _dispatch_living_ids(battle, "ally")
    if not living:
        _dispatch_end_turn(battle)
        return False
    if selected == "ultimate":
        _dispatch_extra_enemy_ultimate(battle, typed_unit)
        _dispatch_end_turn(battle)
        return True
    if kind in {"tiger", "unicorn"} or (kind == "bear" and selected == "special"):
        order = battle.formation["ally"]
        _, centers = enemy_module.blast_target_options(tuple(order), tuple(living))
        candidates = list(centers)
    else:
        candidates = living
    target_id = _choice(battle.rng, candidates)
    if battle.minimal_events and battle.compact_events:
        # Reserve the same event ID without building a discarded payload.
        _omit_native(battle)
    else:
        _emit_native(battle, "enemy.target_selected", "system.enemy_target", unit_id, target_id,
                     ["domain.targeting", "domain.random"],
                     amount={"eligible_targets": candidates,
                             "selection": "max_blast_targets" if len(candidates) != len(living) else "uniform_random"})
    if selected == "basic":
        _dispatch_act(battle, unit_id, "basic", target_id=target_id)
    else:
        _dispatch_extra_enemy_special(battle, typed_unit, target_id)
        _dispatch_end_turn(battle)
    return True


cpdef object critical_multiplier_fast(battle, source_id):
    cdef FastUnitState typed_unit
    typed_unit = <FastUnitState>_map_at(battle.units, source_id)
    typed_unit = _map_get(battle.units, source_id)
    strength = typed_unit.spec.sharpness_strength if typed_unit else 0
    if strength not in (50, 100) or "rune.sharpness" in typed_unit.spec.disabled_mechanics:
        return engine._critical_multiplier_for(0, 0)
    return engine._critical_multiplier_for(strength, engine.RUNE_TUNING["sharpness"]["critical_damage"])


def critical_damage_fast(battle, source_id, amount):
    cdef FastUnitState typed_unit
    typed_unit = <FastUnitState>_map_at(battle.units, source_id)
    """Roll once for each original damage instance, before Shield absorption."""
    typed_unit = _map_get(battle.units, source_id)
    if typed_unit is None or amount <= 0:
        return amount, False
    chance = _dispatch_extra__critical_chance(battle, typed_unit)
    critical = chance >= 100 or (chance > 0 and _randint(battle.critical_rng, 1, 400) <= round(chance * 4))
    if not critical:
        return amount, False
    multiplier = _dispatch_extra__critical_multiplier(battle, source_id)
    return engine.round_ratio(amount * multiplier.numerator, multiplier.denominator), True


cpdef object shadow_cast_bonus_fast(battle, actor):
    cdef FastUnitState typed_unit
    typed_unit = <FastUnitState>actor
    if typed_unit.side != "ally" or not battle._shadow_cast_sources:
        return 0
    return _shadow_bonus_native(battle)


cpdef object critical_chance_fast(battle, actor):
    cdef FastUnitState typed_unit
    typed_unit = <FastUnitState>actor
    chance = typed_unit.effective_critical_chance
    bonus = _dispatch_extra__shadow_cast_bonus(battle, typed_unit)
    return engine._scaled_percent(chance, 100 + bonus) if bonus else chance


cpdef object proc_chance_fast(battle, actor, chance):
    cdef FastUnitState typed_unit
    typed_unit = <FastUnitState>actor
    bonus = _dispatch_extra__shadow_cast_bonus(battle, typed_unit)
    return min(100, engine._scaled_percent(chance, 100 + bonus))


cpdef object can_blood_shield_fast(battle, actor):
    cdef FastUnitState typed_unit
    typed_unit = <FastUnitState>actor
    return typed_unit.alive and typed_unit._get_hp() > engine.round_ratio(typed_unit.base_hp, 5)


def soul_basic_targets_fast(battle, primary):
    cdef FastUnitState typed_unit
    typed_unit = <FastUnitState>_map_at(battle.units, battle.active_actor_id)
    enemies = _dispatch_living_ids(battle, "enemy")
    typed_unit = _map_at(battle.units, battle.active_actor_id)
    if typed_unit.enhance_stacks >= 5:
        return enemies
    if typed_unit.enhance_stacks >= 3:
        if primary not in enemies:
            raise ValueError("Enhanced Blast Basic Attack requires a primary enemy target")
        order = battle.formation["enemy"]
        index = order.index(primary)
        return [uid for uid in order[max(0, index - 1):index + 2]
                if uid in enemies]
    if primary not in enemies:
        raise ValueError("Basic Attack requires an enemy target")
    return [primary]


cpdef object selected_targets_fast(battle, actor, side, target_id):
    cdef FastUnitState typed_unit
    typed_unit = <FastUnitState>actor
    native_alive = _native_target_alive(battle, side, target_id)
    if native_alive is not NotImplemented:
        if not native_alive:
            raise ValueError(f"Select a living {side} target")
        return [target_id]
    if target_id not in _dispatch_living_ids(battle, side):
        raise ValueError(f"Select a living {side} target")
    return [target_id]


cdef list _policy_hp_ties(object battle, list living, bint lowest):
    """Find HP ties in formation order, using native integers when possible."""
    cdef FastUnitState unit
    cdef object uid, extreme
    cdef long long best
    cdef list tied = []
    cdef bint first = True
    for uid in living:
        unit = <FastUnitState>_map_at(battle.units, uid)
        if not unit._core.hp_is_native:
            # Preserve comparisons for custom non-integer or oversized HP.
            extreme = (min((<FastUnitState>_map_at(battle.units, key))._get_hp() for key in living)
                       if lowest else
                       max((<FastUnitState>_map_at(battle.units, key))._get_hp() for key in living))
            return [key for key in living
                    if (<FastUnitState>_map_at(battle.units, key))._get_hp() == extreme]
        if first or (unit._core.hp_native < best if lowest else unit._core.hp_native > best):
            best = unit._core.hp_native
            tied = [uid]
            first = False
        elif unit._core.hp_native == best:
            tied.append(uid)
    return tied


cdef object _policy_single_target(object battle):
    cdef list living = _dispatch_living_ids(battle, "enemy")
    cdef list tied
    cdef object chosen
    cdef int draw
    if not living:
        raise ValueError("There is no living enemy to target")
    draw = _randint(battle.target_rng, 1, 100)
    if draw <= 80:
        tied = _policy_hp_ties(battle, living, draw <= 50)
    else:
        tied = living
    chosen = _choice(battle.target_rng, tied)
    # target.selected is omitted in compact battles, but its ID is reserved.
    _omit_native(battle)
    return chosen


cdef object _policy_blast_target(object battle):
    cdef object formation = battle.formation["enemy"]
    cdef object units = battle.units
    cdef NativeEffectVector order
    cdef NativeEffectMap roster
    cdef FastUnitState unit
    cdef Py_ssize_t i, size
    cdef int score, best = -1
    cdef list tied = []
    cdef list living
    cdef object centers, chosen
    if type(formation) is NativeEffectVector and type(units) is NativeEffectMap:
        order = <NativeEffectVector>formation
        roster = <NativeEffectMap>units
        size = order._size
        for i in range(size):
            unit = <FastUnitState>_map_at(roster, order._at(i))
            if not unit.alive:
                continue
            score = 1
            if i > 0 and (<FastUnitState>_map_at(roster, order._at(i - 1))).alive:
                score += 1
            if i + 1 < size and (<FastUnitState>_map_at(roster, order._at(i + 1))).alive:
                score += 1
            if score > best:
                best = score
                tied = [order._at(i)]
            elif score == best:
                tied.append(order._at(i))
    else:
        living = _dispatch_living_ids(battle, "enemy")
        if living:
            _, centers = engine.blast_target_options(tuple(formation), tuple(living))
            tied = list(centers)
    if not tied:
        raise ValueError("There is no living enemy to target")
    chosen = _choice(battle.target_rng, tied)
    _omit_native(battle)
    return chosen


cdef object _policy_highest_attack(object battle, object actor_id):
    cdef list tied = []
    cdef list living = [uid for uid in _dispatch_living_ids(battle, "ally") if uid != actor_id]
    cdef object uid, attack, highest, chosen
    cdef FastUnitState unit
    for uid in living:
        unit = <FastUnitState>_map_at(battle.units, uid)
        attack = unit.base_attack
        if type(attack) is not int:
            highest = max((<FastUnitState>_map_at(battle.units, key)).base_attack for key in living)
            tied = [key for key in living if (<FastUnitState>_map_at(battle.units, key)).base_attack == highest]
            break
        if not tied or attack > highest:
            highest = attack
            tied = [uid]
        elif attack == highest:
            tied.append(uid)
    chosen = _choice(battle.target_rng, tied)
    _omit_native(battle)
    return chosen


cdef bint _policy_ultimate(object battle, object uid, object profile, object dawn_policy):
    cdef FastUnitState actor = <FastUnitState>_map_at(battle.units, uid)
    cdef object action, target = None, candidates
    cdef int roll
    # Keep the action mapping shared with the reference policy.
    from rating_runner import ULTIMATE_ACTIONS
    action = ULTIMATE_ACTIONS.get(actor.character)
    if not actor.alive or actor.stunned_turns or action is None or actor._get_energy() < actor.spec.ultimate_cost:
        return False
    if action == "investment_ultimate" and not any(
            other != uid for other in _dispatch_living_ids(battle, actor.side)):
        return False
    roll = _randint(battle.action_rng, 1, 100)
    _omit_native(battle)
    if roll > profile["ultimate"]:
        return False
    if action == "investment_ultimate":
        if dawn_policy == "lowest_energy":
            candidates = [other for other in _dispatch_living_ids(battle, "ally") if other != uid]
            target = min(candidates, key=lambda other: (
                (<FastUnitState>_map_at(battle.units, other))._get_energy(),
                -(<FastUnitState>_map_at(battle.units, other)).base_attack))
        else:
            target = _policy_highest_attack(battle, uid)
    rune_act_fast(battle, uid, action, target_id=target)
    return True


cdef object _policy_action(object battle, object uid, object profile):
    cdef FastUnitState actor = <FastUnitState>_map_at(battle.units, uid)
    cdef int character = actor._core.character_code
    cdef bint can_skill = battle.skill_points > 0
    cdef int basic_weight, skill_weight, draw
    from rating_runner import SKILL_ACTIONS
    can_skill = can_skill and actor.character in SKILL_ACTIONS
    if character == _CHAR_AURORA and actor.cosmic_veil_stacks:
        can_skill = True
    if character == _CHAR_SHADE and actor.desolated_prison_turns:
        return "skill"
    if character == _CHAR_LOGAN:
        can_skill = can_skill and _dispatch_extra__can_blood_shield(battle, actor)
    # Profiles supplied by the rating runner contain ordinary positive ints.
    # Keep Python integer arithmetic for user-defined weights.
    if type(profile["basic"]) is not int or type(profile["skill"]) is not int or not (
            0 < profile["basic"] <= 1000000 and 0 < profile["skill"] <= 1000000):
        from rating_runner import _weighted_action
        return _weighted_action(battle, uid, profile)
    basic_weight = profile["basic"]
    skill_weight = profile["skill"] if can_skill else 0
    draw = _randint(battle.action_rng, 1, basic_weight + skill_weight)
    _omit_native(battle)
    return "basic" if draw <= basic_weight else "skill"


cdef int _policy_enhances(object battle, FastUnitState actor) except -1:
    cdef int affordable = min(battle.skill_points, 5 - actor.enhance_stacks)
    cdef int total, draw, boundary = 0, selected = 0
    cdef object count, weight
    from rating_runner import SOUL_ENHANCE_WEIGHTS
    eligible = {count: weight for count, weight in SOUL_ENHANCE_WEIGHTS.items() if count <= affordable}
    if not eligible:
        raise ValueError("Soul needs at least one Skill Point to select Skill")
    total = sum(eligible.values())
    draw = _randint(battle.action_rng, 1, total)
    selected = next(iter(eligible))
    for count, weight in eligible.items():
        boundary += weight
        if draw <= boundary:
            selected = count
            break
    _omit_native(battle)
    return selected


cdef void _policy_ally_turn(object battle, object uid, object profile) except *:
    cdef FastUnitState actor
    cdef object choice, target
    cdef int character
    cdef int count, i
    if not _dispatch_start_turn(battle, uid):
        return
    if battle.outcome is not None:
        _dispatch_end_turn(battle)
        return
    actor = <FastUnitState>_map_at(battle.units, uid)
    choice = _policy_action(battle, uid, profile)
    character = actor._core.character_code
    if choice == "skill":
        if character == _CHAR_SHADE:
            _policy_rune_action(battle, actor, uid, _ACT_ECLIPSE, "eclipse", None)
            return
        if character == _CHAR_AURORA:
            _policy_rune_action(battle, actor, uid, _ACT_RADIANT_GLOW, "radiant_glow", None)
            return
        if character == _CHAR_ANGEL:
            target = (_policy_blast_target(battle) if actor.tidal_wave_mode == 1
                      else _policy_single_target(battle) if actor.tidal_wave_mode == 2 else None)
            _policy_rune_action(battle, actor, uid, _ACT_TIDAL_WAVE, "tidal_wave", target)
            return
        if character == _CHAR_SOUL:
            count = _policy_enhances(battle, actor)
            for i in range(count):
                _policy_rune_action(battle, actor, uid, _ACT_ENHANCE, "enhance", None)
        if character == _CHAR_DAWN and any(other != uid for other in _dispatch_living_ids(battle, "ally")):
            _policy_rune_action(battle, actor, uid, _ACT_SPONSOR, "sponsor", _policy_highest_attack(battle, uid))
            return
        if character == _CHAR_DYLAN:
            _policy_rune_action(battle, actor, uid, _ACT_FIRST_STRIKE, "first_strike", _policy_single_target(battle))
            return
        if character == _CHAR_LUNA:
            _policy_rune_action(battle, actor, uid, _ACT_EXPOSED, "exposed", None)
            return
        if character == _CHAR_LILY:
            _policy_rune_action(battle, actor, uid, _ACT_ARCANE_ACID, "arcane_acid", None)
            return
        if character == _CHAR_TSUNADE:
            _policy_rune_action(battle, actor, uid, _ACT_BODY_SLAM, "body_slam", _policy_blast_target(battle))
            return
        if character == _CHAR_LOGAN:
            _policy_rune_action(battle, actor, uid, _ACT_BLOOD_SHIELD, "blood_shield", None)
            return
    if (character == _CHAR_DYLAN or character == _CHAR_LOGAN):
        target = _policy_blast_target(battle)
    elif (character == _CHAR_SOUL or character == _CHAR_DAWN or character == _CHAR_TSUNADE or character == _CHAR_ANGEL):
        target = _policy_single_target(battle)
    else:
        target = None
    _policy_rune_action(battle, actor, uid, _ACT_BASIC, "basic", target)


def run_compact_battle_loop(battle, profile, max_turns, dawn_target_policy):
    """Run the rating policy in Cython for standard compact battles."""
    cdef Py_ssize_t completed = 0, limit
    cdef bint changed
    cdef object ready, uid, other
    cdef FastUnitState actor
    if (not _standard_battle(battle) or not battle._fast_state
            or not battle.minimal_events or not battle.compact_events
            or type(max_turns) is not int or not 0 <= max_turns <= 2147483647
            or any(not isinstance(unit, FastUnitState) for unit in battle.units.values())):
        return NotImplemented
    limit = max_turns
    while battle.outcome is None and completed < limit:
        ready = ready_turns_fast(battle)
        if ready is NotImplemented:
            ready = _dispatch_extra_ready_turns(battle)
        if not ready:
            raise RuntimeError("Battle returned no ready units")
        changed = False
        if battle._energy_ready_allies:
            for other in battle.formation["ally"]:
                if other not in battle._energy_ready_allies:
                    continue
                if _policy_ultimate(battle, other, profile, dawn_target_policy):
                    changed = True
                    if battle.outcome is not None:
                        break
        if battle.outcome is not None:
            break
        if changed:
            ready = [uid for uid, unit in battle.units.items()
                     if (<FastUnitState>unit).alive and (<FastUnitState>unit).action_progress >= 1]
        if not ready:
            continue
        if len(ready) == 1:
            uid = ready[0]
        else:
            uid = _choice(battle.tie_rng, ready)
            _omit_native(battle)
        actor = <FastUnitState>_map_at(battle.units, uid)
        if actor.side == "enemy":
            enemy_turn_fast(battle, uid)
        else:
            _policy_ally_turn(battle, uid, profile)
        completed += 1
    return completed


def apply_taunt_fast(battle, target_id, percent, turns, source_id, *, refresh=False, caused_by=None):
    cdef FastUnitState typed_unit
    typed_unit = <FastUnitState>_map_at(battle.units, target_id)
    percent = engine.round_percent(percent)
    target, source = _map_at(battle.units, target_id), _map_at(battle.units, source_id)
    if not 0 < percent <= 100 or turns <= 0:
        raise ValueError("Taunt requires a chance from 1 to 100 and positive duration")
    if not target.alive or not source.alive or target.spec.side == source.spec.side:
        raise ValueError("Taunt requires living opponents")
    existing = next((t for t in target.taunts if t.source_id == source_id), None)
    if refresh and existing:
        before = existing.remaining_turns
        existing.remaining_turns = turns
        existing.percent = percent
        _emit_native(battle, "status.refreshed", "status.taunt", source_id, target_id,
                   ["domain.status", "effect.debuff", "effect.taunt"],
                   amount={"chance_percent": percent, "remaining": turns},
                   state_change={"field": "taunt_duration", "before": before,
                                 "after": turns}, caused_by=caused_by,
                   effect_instance_id=existing.instance_id,
                   duration={"value": turns, "unit": "target_turns",
                             "remaining": turns})
        return
    instance = _emit_native(battle, "status.applied", "status.taunt", source_id, target_id,
                          ["domain.status", "effect.debuff", "effect.taunt"],
                          amount={"chance_percent": percent, "duration": turns,
                                  "refresh_on_reapplication": refresh},
                          caused_by=caused_by,
                          duration={"value": turns, "unit": "target_turns",
                                    "remaining": turns})
    target.taunts.append(_new_effect("TauntState", source_id, percent, turns, instance))


def emit_full_event(battle, event_type, mechanic_id, actor_id, target_id, tags, *,
                    amount=None, state_change=None, caused_by=None, duration=None,
                    effect_instance_id=None, damage_type=None, target_shape=None,
                    damage_distribution=None, multiplier_quarters=None, cycle_number=None):
    """Serialize a complete event with the same IDs and schema as the reference."""
    import two_tone as reference
    cdef long long sequence = battle.sequence + 1
    cdef object ids = reference._EVENT_IDS
    cdef object event_id
    battle.sequence = sequence
    event_id = ids[sequence] if sequence < len(ids) else f"evt_{sequence:05d}"
    cycle_number = (cycle_number if cycle_number is not None else
                    battle.elapsed_cycles.numerator // battle.elapsed_cycles.denominator + 1)
    actor = battle.units.get(actor_id) if actor_id else None
    rotation = (Fraction(actor.effective_speed, battle.cycle_value)
                if actor else None)
    event = {
        "schema_version": "1.0", "event_id": event_id,
        "battle_id": "battle_01", "sequence": battle.sequence,
        "round": cycle_number,
        "turn_id": f"turn_{battle.turn_counter:05d}" if battle.turn_counter else None,
        "cycle_id": f"cycle_{cycle_number:05d}",
        "cycle_number": cycle_number,
        "elapsed_cycles_exact": str(battle.elapsed_cycles),
        "event_type": event_type, "mechanic_id": mechanic_id,
        "actor_id": actor_id, "target_id": target_id,
        "tags": list(dict.fromkeys(tags)), "amount": amount or {},
        "state_change": state_change,
        "caused_by": caused_by or [], "duration": duration,
        "effect_instance_id": effect_instance_id,
        "cycle_value": battle.cycle_value,
        "damage_type": damage_type, "target_shape": target_shape,
        "damage_distribution": damage_distribution,
        "multiplier_quarters": multiplier_quarters,
        "rotation_value": ({"numerator": rotation.numerator,
                            "denominator": rotation.denominator} if rotation else None),
    }
    battle._event_log.append(event)
    return event_id


def battle_state_fast(battle):
    """Serialize typed combat state, retaining effect and rune instance IDs."""
    import two_tone as reference
    cdef FastUnitState unit
    cdef dict units = {}
    cdef object unit_id
    for unit_id in battle.units:
        unit = <FastUnitState>battle.units[unit_id]
        units[unit_id] = {
            "name": unit.spec.name, "side": unit.spec.side,
            "hp": unit.current_hp, "max_hp": unit.spec.stats.hp,
            "critical_chance": battle._critical_chance(unit),
            "critical_boost_stacks": len(unit.timed_critical_boosts),
            "blood_pact_empowered_turns": {
                source: boost["remaining_turns"] for source, boost in unit.blood_pact_boosts.items()},
            "desolated_prison_turns": unit.desolated_prison_turns,
            "energy": unit.energy, "ultimate_cost": unit.spec.ultimate_cost,
            "attack": unit.effective_attack, "speed": unit.effective_speed,
            "attack_boost_percent": unit.attack_boost_percent,
            "fortified_percent": min(50, unit.fortified_percent),
            "bleed_stacks": len(unit.bleed_stacks),
            "action_progress": f"{unit.action_progress.numerator}/{unit.action_progress.denominator}",
            "downed": unit.downed, "removed": unit.removed,
            "stunned_turns": unit.stunned_turns,
            "enhance_stacks": unit.enhance_stacks,
            "next_basic_amplification_percent": unit.next_basic_amplification_percent,
            "next_magical_amplification_percent": sum(
                s["percent"] for s in unit.next_magical_amplification_sources),
            "rune_sets": battle.rune_state(unit_id),
            "follow_up_charges": unit.follow_up_charges,
            "marks": dict(unit.marks),
            "mark_stacks": {"exposed": len(unit.exposed_stacks)},
            "exposed_mark_durations": [
                stack.remaining_turns for stack in unit.exposed_stacks],
            "physical_defense": unit.effective_defenses[0],
            "magical_defense": unit.effective_defenses[1],
            "shred_sources": [{"kind": e.kind, "percent": e.percent,
                               "remaining_turns": e.remaining_turns,
                               "source_id": e.source_id, "instance_id": e.instance_id}
                              for e in unit.shred_effects],
            "vulnerability_percent": unit.vulnerability_percent,
            "vulnerability_sources": [
                {"percent": effect.percent,
                 "remaining_turns": effect.remaining_turns,
                 "effect_instance_id": effect.instance_id}
                for effect in unit.vulnerability_effects],
            "meteor_shower_charges": unit.meteor_shower_charges,
            "shield": sum(shield.amount for shield in unit.shields),
            "shield_sources": [reference._effect_record(shield) for shield in unit.shields],
            "taunts": [reference._effect_record(taunt) for taunt in unit.taunts],
            "reflect_sources": [reference._effect_record(effect) for effect in unit.reflect_effects],
            "cosmic_veil_stacks": unit.cosmic_veil_stacks,
            "radiant_glow": {k: v.copy() for k, v in unit.radiant_glow.items()},
            "prismatic_field_turns": unit.prismatic_field_turns,
            "tidal_wave_mode": unit.tidal_wave_mode + 1,
            "empowered_hydration_turns": unit.empowered_hydration_turns,
            "slows": [effect.copy() for effect in unit.slows],
        }
    return {
        "cycle_value": battle.cycle_value,
        "elapsed_cycles": f"{battle.elapsed_cycles.numerator}/{battle.elapsed_cycles.denominator}",
        "skill_points": battle.skill_points,
        "maximum_skill_points": battle.max_skill_points,
        "active_actor_id": battle.active_actor_id,
        "units": units,
    }
