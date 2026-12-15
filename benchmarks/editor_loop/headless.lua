-- Run with nvim --headless -u NONE -i NONE -l headless.lua; see README.
local api = vim.api
local base = vim.fs.dirname(debug.getinfo(1, 'S').source:sub(2))
local cwd = assert(vim.env.SNEK_DEMO_CWD)
local python = assert(vim.env.SNEK_DEMO_PYTHON)
local path = cwd .. '/test_editor demo.py'
local source = vim.fn.readfile(path, 'b')
local odd = [[odd :: "quote" ' $; \ λ]]
local odd_selector = path .. '::test_price[' .. odd .. ']'

local function anchor(needle)
  for i, line in ipairs(source) do
    if line:find(needle, 1, true) then return i end
  end
  error('No fixture anchor for ' .. needle)
end

local function move(needle)
  api.nvim_win_set_cursor(0, { anchor(needle), 0 })
end

local function content(buf)
  return table.concat(api.nvim_buf_get_lines(buf, 0, -1, false), '\n')
end

local function contains(haystack, needle)
  assert(haystack:find(needle, 1, true), 'Expected ' .. vim.inspect(needle) .. ' in:\n' .. haystack)
end

local saved_hint = 'Only the saved failures ran, not their original suite or order.'
local function no_saved_hint(shown)
  assert(not shown:find(saved_hint, 1, true), 'Unexpected saved-selection hint:\n' .. shown)
end

local function wait(label, condition)
  assert(vim.wait(10000, condition, 10), 'Timed out: ' .. label .. '\n' .. api.nvim_exec2('messages', { output = true }).output)
end

local function keys(value)
  api.nvim_feedkeys(api.nvim_replace_termcodes(value, true, false, true), 'mx', false)
end

local function scratch_header(buf, prefix)
  return api.nvim_buf_is_loaded(buf) and vim.bo[buf].buftype == 'nofile'
    and api.nvim_buf_get_lines(buf, 0, 1, false)[1]:sub(1, #prefix) == prefix
end

local function report_buffer()
  for _, buf in ipairs(api.nvim_list_bufs()) do
    if scratch_header(buf, 'Snektest ') then return buf end
  end
end

local function in_picker()
  return scratch_header(api.nvim_get_current_buf(), 'Select one exact case')
end

local function tick()
  local buf = report_buffer()
  return buf and api.nvim_buf_get_changedtick(buf) or 0
end

local function next_report(label, action)
  local old, start = tick(), vim.uv.hrtime()
  action()
  assert(tick() == old, 'Command completed synchronously')
  wait('new report', function() return tick() > old end)
  print(('%s: %.1f ms'):format(label, (vim.uv.hrtime() - start) / 1e6))
  return content(assert(report_buffer()))
end

local function report_row(needle)
  vim.cmd.SnekOutput()
  for i, line in ipairs(api.nvim_buf_get_lines(0, 0, -1, false)) do
    if line:find(needle, 1, true) then api.nvim_win_set_cursor(0, { i, 0 }); return end
  end
  error('No result row: ' .. needle)
end

local function messages()
  return api.nvim_exec2('messages', { output = true }).output
end

local function refused(action, needle, marker)
  local old = tick()
  vim.cmd.messages('clear')
  local ok, err = pcall(action)
  if ok then
    wait(needle, function() return tick() ~= old or messages():find(needle, 1, true) ~= nil end)
  end
  if marker and vim.fn.filereadable(marker) == 1 then
    error('Refused rerun executed bodies: ' .. table.concat(vim.fn.readfile(marker), ', '))
  end
  assert(tick() == old, 'Refusal produced a new execution report')
  contains(ok and messages() or tostring(err), needle)
end

local function save_fixture(lines)
  assert(vim.fn.writefile(lines, path, 'b') == 0)
  vim.cmd.edit({ bang = true })
end

assert(vim.fn.getcwd() ~= cwd, 'Launch nvim from outside the fixture cwd to test explicit cwd')
dofile(base .. '/snektest.lua').setup({ cwd = cwd, python = python, trusted = true })
vim.cmd.edit(vim.fn.fnameescape(path))
local editor = api.nvim_get_current_win()
assert(vim.fn.mkdir('snektest:', 'p') == 1, 'Use a fresh disposable editor cwd')
local function unrelated_file(name)
  local path = 'snektest:/' .. name
  assert(vim.fn.writefile({ 'saved file content' }, path) == 0)
  local buf = vim.fn.bufadd(path)
  vim.fn.bufload(buf)
  api.nvim_buf_set_lines(buf, 0, -1, false, { 'unrelated unsaved ' .. name })
  assert(vim.fn.bufnr('snektest://' .. name) == buf, 'Expected legacy name lookup to match an unrelated file')
  return buf
end
local unrelated_output = unrelated_file('output')
local unrelated_choices = unrelated_file('cases')

move('assert_eq(len')
local output = next_report('nearest declaration', vim.cmd.SnekNearest)
contains(output, 'passed  ' .. path .. '::test_plain')
contains(output, 'plain capture from demo project')
no_saved_hint(output)
assert(not output:find('test_price', 1, true), 'Nearest fell back to the whole file')
assert(api.nvim_buf_is_loaded(unrelated_output) and vim.bo[unrelated_output].modified)
assert(content(unrelated_output) == 'unrelated unsaved output', 'Report clobbered an unrelated buffer')
report_row('passed  ')
refused(function() keys('f') end, 'No traceback location in the selected Python file; use d')
keys('d')
assert(api.nvim_get_current_win() == editor and api.nvim_win_get_cursor(0)[1] == anchor('@test('))

local edited_plain = vim.deepcopy(source)
edited_plain[anchor('print(f"plain')] = '    print("edited still-plain test")'
save_fixture(edited_plain)
output = next_report('edited plain rerun', vim.cmd.SnekRerun)
contains(output, 'passed  ' .. path .. '::test_plain')
contains(output, 'edited still-plain test')

-- A bare ::test_plain can run every row after conversion, even if there is only one.
local marker = cwd .. '/converted-bodies.txt'
assert(vim.fn.filereadable(marker) == 0, 'Use a fresh disposable project')
for _, ids in ipairs({ { 'only' }, { 'first', 'second' } }) do
  local converted = vim.deepcopy(source)
  converted[anchor('@test(')] = '@cases(mark="fast")'
  converted[anchor('def test_plain')] = 'def test_plain(value: str) -> None:'
  converted[anchor('print(f"plain')] = '    with Path("converted-bodies.txt").open("a", encoding="utf-8") as marker:'
  converted[anchor('assert_eq(len')] = '        _ = marker.write(value + "\\n")'
  for _, id in ipairs(ids) do
    table.insert(converted, anchor('def _not_a_test'), ('test_plain.case("%s", "%s")'):format(id, id))
  end
  save_fixture(converted)
  refused(vim.cmd.SnekRerun, 'Previous plain test is no longer an exact target; use :SnekNearest', marker)
end
save_fixture(source)

move('no nearest-test fallback')
refused(vim.cmd.SnekNearest, 'Cursor is not in a collected test')
move('17, expected=19')
output = next_report('exact registration', vim.cmd.SnekNearest)
contains(output, 'failed  ' .. odd_selector)
contains(output, 'price capture: 17')
assert(not output:find('[small]', 1, true), 'Registration ran sibling case')
report_row('failed  ')
keys('f')
assert(api.nvim_buf_get_name(0) == path and api.nvim_win_get_cursor(0)[1] == anchor('assert_eq(actual'))
report_row('failed  ')
keys('d')
assert(api.nvim_win_get_cursor(0)[1] == anchor('def test_price') - 1)

output = next_report('failed preview and run', vim.cmd.SnekFailed)
contains(output, 'failed  ' .. odd_selector:sub(#cwd + 2))
contains(output, 'price capture: 17')
no_saved_hint(output)
report_row('failed  ')
keys('d') -- --failed preview has no declaration location; collect the exact row on demand.
wait('declaration from history', function()
  return api.nvim_buf_get_name(0) == path and api.nvim_win_get_cursor(0)[1] == anchor('def test_price') - 1
end)

move('test_square.case(')
vim.cmd.SnekNearest()
wait('case picker', in_picker)
assert(api.nvim_buf_is_loaded(unrelated_choices) and vim.bo[unrelated_choices].modified)
assert(content(unrelated_choices) == 'unrelated unsaved cases', 'Picker clobbered an unrelated buffer')
contains(content(0), 'test_square[row 2]')
contains(content(0), 'test_square[row 3]')
local changed = vim.deepcopy(source)
changed[anchor('print(f"square')] = '    print(f"edited square capture: {value}")'
assert(vim.fn.writefile(changed, path, 'b') == 0)
refused(function() keys('<CR>') end, 'Source changed on disk')
-- A stale editor buffer is not accepted merely because its modified flag is clear.
api.nvim_set_current_win(editor)
refused(vim.cmd.SnekNearest, 'Buffer differs from disk')
vim.cmd.edit({ bang = true })
move('test_square.case(')
vim.cmd.SnekNearest()
wait('fresh case picker', in_picker)
api.nvim_win_set_cursor(0, { 3, 0 })
output = next_report('commit picker choice', function() keys('<CR>') end)
contains(output, 'passed  ' .. path .. '::test_square[row 3]')
contains(output, 'edited square capture: 3')
assert(not output:find('row 2', 1, true), 'Picker ran unchosen case')

local exact_rerun = vim.deepcopy(changed)
exact_rerun[#exact_rerun] = 'with Path("exact-imports.txt").open("a", encoding="utf-8") as imports:'
table.insert(exact_rerun, '    _ = imports.write("imported\\n")')
table.insert(exact_rerun, '')
save_fixture(exact_rerun)
move('no nearest-test fallback')
output = next_report('previous exact selection', vim.cmd.SnekRerun)
contains(output, 'passed  ' .. path .. '::test_square[row 3]')
assert(vim.deep_equal(vim.fn.readfile(cwd .. '/exact-imports.txt'), { 'imported' }), 'Exact rerun collected twice')
save_fixture(changed)
api.nvim_buf_set_lines(0, 0, 0, false, { '# unsaved' })
refused(vim.cmd.SnekNearest, 'Save the buffer first')
refused(vim.cmd.SnekRerun, 'Save the buffer first')
refused(vim.cmd.SnekFailed, 'Save the buffer first')
vim.cmd.edit({ bang = true })

move('17, expected=19')
local debug_start = vim.uv.hrtime()
vim.cmd.SnekDebug()
wait('PDB prompt', function() return vim.bo.buftype == 'terminal' and content(0):find('(Pdb)', 1, true) end)
print(('post-mortem prompt: %.1f ms'):format((vim.uv.hrtime() - debug_start) / 1e6))
local job = vim.bo.channel
assert(vim.fn.chansend(job, 'p actual\n') > 0)
wait('PDB frame-local actual', function() return content(0):find('\n17', 1, true) ~= nil end)
assert(vim.fn.chansend(job, 'q\n') > 0)
local debug_exit = vim.fn.jobwait({ job }, 5000)[1]
assert(debug_exit == 1, 'Expected failing debug run, got ' .. debug_exit .. ':\n' .. content(0))
vim.cmd.stopinsert()
vim.cmd.close({ bang = true })
api.nvim_set_current_win(editor)
local function failed_report(label)
  next_report(label, vim.cmd.SnekFailed)
  vim.cmd.SnekOutput()
  local shown = content(0)
  assert(api.nvim_get_current_buf() == report_buffer(), ':SnekOutput did not focus the report')
  api.nvim_set_current_win(editor)
  return shown
end

output = failed_report('empty failed history')
contains(output, 'No saved failures.')
no_saved_hint(output)
assert(vim.fn.filereadable(cwd .. '/must-not-write.xml') == 0, 'Wrote configured JUnit report')

-- Record the actual order-dependent failure, not a hand-written history file.
local function seed_reversed_failure()
  local run = vim.system({ python, '-B', '-m', 'snektest', '--no-json-output', '--no-mark',
    '--no-junit-output', '--reverse', path .. '::test_order_sensitive', path .. '::test_order_polluter' },
    { cwd = cwd, text = true }):wait(10000)
  local console = run.stdout .. run.stderr
  assert(run.code == 1, 'Expected reversed pair to fail:\n' .. console)
  contains(console, '::test_order_sensitive')
  contains(console, 'previous test ran')
  contains(console, 'Replay order:')
end

seed_reversed_failure()
output = failed_report('order-dependent saved failure passes alone')
contains(output, '| test_run | exit 0')
contains(output, 'passed  test_editor demo.py::test_order_sensitive')
assert(not output:find('::test_order_polluter', 1, true), 'History reran the original suite')
contains(output, saved_hint)
contains(output, 'original console')
contains(output, 'Replay order:')
output = failed_report('passing subset cleared failure history')
contains(output, 'No saved failures.')
no_saved_hint(output)

for _, outcome in ipairs({ { 'skip', 'skipped' }, { 'xfail', 'expected_failure' } }) do
  seed_reversed_failure()
  local nonpass = vim.deepcopy(changed)
  nonpass[anchor('from snektest import')] = 'lazy from snektest import assert_eq, cases, test, ' .. outcome[1]
  nonpass[anchor('assert_eq(_order_state')] = '    ' .. outcome[1] .. '("saved test did not pass")'
  save_fixture(nonpass)
  output = failed_report('saved failure now ' .. outcome[2])
  contains(output, '| test_run | exit 0')
  contains(output, outcome[2] .. '  test_editor demo.py::test_order_sensitive')
  contains(output, 'saved test did not pass')
  no_saved_hint(output)
  save_fixture(changed)
end

seed_reversed_failure()
local stale_history = vim.deepcopy(changed)
stale_history[anchor('def test_order_sensitive')] = 'def test_renamed_order_sensitive() -> None:'
save_fixture(stale_history)
output = failed_report('stale failed history')
contains(output, '| error | exit 2')
no_saved_hint(output)
save_fixture(changed)

-- A removed exact row must fail collection, never fall back to its function.
local without_row = vim.deepcopy(changed)
table.remove(without_row, anchor('17, expected=19'))
without_row[anchor('print(f"price')] = '    _ = Path("stale-body.txt").write_text(str(actual), encoding="utf-8")'
save_fixture(without_row)
output = next_report('stale exact rerun', vim.cmd.SnekRerun)
contains(output, '| error | exit 2')
contains(output, 'No parameterized case `' .. odd .. '`')
assert(vim.fn.filereadable(cwd .. '/stale-body.txt') == 0, 'Stale rerun ran a sibling')
save_fixture(changed)

move('raise RuntimeError from batch')
next_report('nested diagnostic report', vim.cmd.SnekNearest)
vim.cmd.SnekOutput()
output = content(0)
contains(output, 'error  ' .. path .. '::test_nested_diagnostic')
contains(output, 'Exception (RuntimeError):')
contains(output, 'Cause (ExceptionGroup):')
contains(output, 'manifest batch failed')
contains(output, 'checking staged entries')
contains(output, 'Member 1 (ExceptionGroup):')
contains(output, 'manifest details')
contains(output, 'Member 1 (ValueError):')
contains(output, 'bad manifest entry')
contains(output, 'retry after rebuilding the manifest')
contains(output, 'Member 2 (TypeError):')
contains(output, 'Nested diagnostic details truncated.')
assert(not output:find('extra member 39', 1, true), 'Rendered beyond diagnostic budget')
assert(not output:find('hidden explicit-cause context', 1, true), 'Rendered context hidden by explicit cause')
report_row('retry after rebuilding the manifest')
keys('f')
assert(api.nvim_get_current_win() == editor and api.nvim_win_get_cursor(0)[1] == anchor('raise RuntimeError from batch'))

-- A real teardown exception has frames, but none in the selected test file.
assert(vim.fn.writefile(vim.split([[lazy from collections.abc import Generator

lazy from snektest import fixture


@fixture
def broken() -> Generator[None]:
    yield
    try:
        _ = int("hidden from-None context")
    except ValueError:
        leaf = OSError("temporary output could not close")
        leaf.add_note("external cleanup note")
        msg = "external teardown failed"
        raise ExceptionGroup(msg, [leaf]) from None
]], '\n', { plain = true }), cwd .. '/external_fixture.py', 'b') == 0)
local external = vim.deepcopy(source)
local external_line = #external
vim.list_extend(external, vim.split([[from external_fixture import broken


@test
def test_external_teardown() -> None:
    broken()
]], '\n', { plain = true }))
save_fixture(external)
api.nvim_win_set_cursor(0, { external_line + 6, 0 })
next_report('external teardown report', vim.cmd.SnekNearest)
vim.cmd.SnekOutput()
output = content(0)
contains(output, '| test_run | exit 1')
contains(output, 'passed  ' .. path .. '::test_external_teardown')
contains(output, 'Function fixture teardown [broken] (ExceptionGroup):')
contains(output, 'external teardown failed')
contains(output, 'Member 1 (OSError):')
contains(output, 'temporary output could not close')
contains(output, 'external cleanup note')
assert(not output:find('hidden from-None context', 1, true), 'Rendered context suppressed by from None')
report_row('external cleanup note')
refused(function() keys('f') end, 'No traceback location in the selected Python file; use d')
keys('d')
assert(api.nvim_get_current_win() == editor and api.nvim_win_get_cursor(0)[1] == external_line + 4)
output = failed_report('saved fixture teardown still fails')
contains(output, '| test_run | exit 1')
contains(output, 'passed  test_editor demo.py::test_external_teardown')
contains(output, 'Function fixture teardown [broken] (ExceptionGroup):')
no_saved_hint(output)
print('editor loop headless checks passed')
vim.cmd.qa({ bang = true })
