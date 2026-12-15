-- Offline Neovim 0.12 demo for an already-supervised, trusted v1 result.
-- No tests/commands are launched here. Archived temp source is gone: map only
-- the selected consumer file, and only if a verified matching source is supplied.
local raw, expected, matching_source = unpack(arg)
assert(raw and expected, 'supply a raw v1 document and exact selector')
local input = vim.fn.readfile(raw, 'b')
local doc = vim.json.decode(table.concat(input, '\n'))
assert(doc.schema_version == 1 and doc.kind == 'test_run')
local selected = assert(expected:match('^(.-)::'))
local entries = {}

local function diagnostic(scope, exception)
  if type(exception) ~= 'table' or exception == vim.NIL then return end
  local line = nil
  for _, frame in ipairs(exception.traceback or {}) do
    if frame.file:sub(-#selected - 1) == ('/' .. selected) then line = frame.line end
  end
  local primary = { text = scope .. ' / ' .. exception.type }
  if line and matching_source then
    primary.filename, primary.lnum = matching_source, line
  end
  table.insert(entries, primary)
  if line then table.insert(entries, { text = '  source: ' .. selected .. ':' .. line }) end
  local function lines(label, value)
    for i, part in ipairs(vim.split(value, '\n', { plain = true })) do
      table.insert(entries, { text = (i == 1 and '  ' .. label .. ': ' or '    ') .. part })
    end
  end
  lines('message', exception.message)
  for _, note in ipairs(exception.notes or {}) do lines('note', note) end
  for j, member in ipairs(exception.exceptions or {}) do diagnostic(scope .. '.' .. j, member) end
  if exception.cause ~= vim.NIL then diagnostic(scope .. ' cause', exception.cause) end
  -- v1 may store even a suppressed context, without a visibility flag.
  -- Don't label implicit context as visible; the raw v1 document retains it.
end

local found = false
for _, row in ipairs(doc.tests) do
  if row.name == expected then
    found = true
    table.insert(entries, { text = row.status .. ' ' .. row.name })
    diagnostic('body', row.exception)
    for _, issue in ipairs(row.fixture_teardown_failures or {}) do
      diagnostic('fixture teardown ' .. issue.fixture_name, issue.exception)
    end
  end
end
assert(found)
assert(vim.fn.setqflist({}, 'r', { title = 'Snektest v1 diagnostic', items = entries }) == 0)
local round_trip = vim.fn.getqflist()
assert(#round_trip == #entries)
for i, row in ipairs(round_trip) do
  assert(row.text == entries[i].text, 'quickfix lost text')
  print(row.text)
end
vim.cmd('qa!')
