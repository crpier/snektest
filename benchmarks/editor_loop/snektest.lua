-- External editor-loop prototype. No installation or auto-discovery.
local M = {}
local api, uv = vim.api, vim.uv
local module = vim.fn.fnamemodify(debug.getinfo(1, 'S').source:sub(2), ':p')
local bridge = vim.fs.joinpath(vim.fs.dirname(module), 'collect_location.py')
local versions = { ['0.17.0'] = true, ['0.17.1.dev0'] = true }

local function text(value)
  return vim.fn.strtrans(tostring(value))
end

local function refuse(message)
  error(message, 0)
end

local function file_part(selector)
  local sep = selector:find('::', 1, true)
  return sep and selector:sub(1, sep - 1) or refuse('Expected an exact selector')
end

local function panel(buf, name, lines, enter)
  -- Name lookup is pattern-based; only reuse a scratch buffer we created.
  if not buf or not api.nvim_buf_is_loaded(buf) or vim.bo[buf].buftype ~= 'nofile' then
    buf = api.nvim_create_buf(false, true)
    -- An unrelated buffer may already own the exact title. Leave ours unnamed.
    pcall(api.nvim_buf_set_name, buf, name)
  end
  vim.bo[buf].modifiable = true
  api.nvim_buf_set_lines(buf, 0, -1, false, lines)
  vim.bo[buf].modifiable = false
  local win = vim.fn.bufwinid(buf)
  if win == -1 then
    win = api.nvim_open_win(buf, enter, { split = 'below', win = -1, height = 10 })
  elseif enter then
    api.nvim_set_current_win(win)
  end
  api.nvim_win_set_cursor(win, { 1, 0 })
  return buf, win
end

function M.setup(opts)
  assert(opts.trusted == true, 'Explicitly trust cwd and its test imports')
  assert(vim.fn.has('nvim-0.12') == 1 and vim.fn.has('linux') == 1, 'Use Neovim 0.12+ on Linux')
  assert(opts.cwd:sub(1, 1) == '/' and opts.python:sub(1, 1) == '/', 'Use absolute cwd/python paths')
  local cwd = assert(uv.fs_realpath(opts.cwd), 'Unknown project cwd')
  assert(cwd ~= '/' and vim.fn.isdirectory(cwd) == 1, 'Use a project directory, not /')
  assert(vim.fn.executable(opts.python) == 1, 'Python executable not found')
  local timeout = opts.timeout_ms or 30000
  assert(timeout >= 100 and timeout <= 600000, 'timeout_ms must be 100–600000')
  local last, active, terminal, picker, report, output_panel

  local function protected(fn)
    return function(...)
      local ok, err = pcall(fn, ...)
      if not ok then
        vim.notify('Snektest: ' .. tostring(err), vim.log.levels.ERROR)
      end
    end
  end

  local function inside(path)
    local abs = path:sub(1, 1) == '/' and path or cwd .. '/' .. path
    local real = uv.fs_realpath(abs)
    if not real or real:sub(1, #cwd + 1) ~= cwd .. '/' or not abs:match('%.py$') or abs:find('::', 1, true) then
      refuse('Expected a Python file inside the configured cwd: ' .. text(path))
    end
    return abs, real
  end

  local function saved(path, expected)
    local abs, real = inside(path)
    local stat = uv.fs_stat(real)
    if not stat or stat.type ~= 'file' or stat.size > 2 * 1024 * 1024 then
      refuse('Expected a regular Python file of at most 2 MiB: ' .. text(abs))
    end
    local file = assert(io.open(real, 'rb'))
    local content = file:read(2 * 1024 * 1024 + 1)
    file:close()
    if not content then content = '' end
    if #content > 2 * 1024 * 1024 then refuse('Python source grew beyond 2 MiB') end
    if expected and (content ~= expected.content or real ~= expected.real) then
      refuse('Source changed on disk; run again for fresh locations: ' .. text(abs))
    end
    for _, buf in ipairs(api.nvim_list_bufs()) do
      local name = api.nvim_buf_get_name(buf)
      if api.nvim_buf_is_loaded(buf) and (name == abs or uv.fs_realpath(name) == real) then
        local bo = vim.bo[buf]
        if bo.modified then refuse('Save the buffer first: ' .. text(name)) end
        if bo.binary or bo.bomb or bo.fileformat == 'mac' then
          refuse('Use a normal UTF-8 Python buffer (LF or CRLF, no BOM)')
        end
        local eol = bo.fileformat == 'dos' and '\r\n' or '\n'
        local buffer = table.concat(api.nvim_buf_get_lines(buf, 0, -1, false), eol)
        if bo.endofline and content ~= '' then buffer = buffer .. eol end
        if content ~= buffer then refuse('Buffer differs from disk; reload it: ' .. text(name)) end
      end
    end
    return { content = content, real = real }
  end

  local function cli(...)
    return { opts.python, '-B', '-m', 'snektest', '--backend', 'asyncio', '--no-mark', '--no-junit-output', ... }
  end

  local function kill(job)
    -- vim.system(detach=true) makes a process group on Linux. Kill it, not just Python.
    if not uv.kill(-job.pid, 9) and not job:is_closing() then job:kill(9) end
  end

  local function process(argv, callback)
    local timer, stopped
    local job = vim.system(argv, { cwd = cwd, detach = true }, function(result)
      timer:close()
      vim.schedule(function()
        if not active then return end -- editor exiting
        active = nil
        protected(function()
          if stopped then refuse(stopped) end
          local ok, doc = pcall(vim.json.decode, result.stdout or '')
          if not ok or type(doc) ~= 'table' then
            refuse(('No valid JSON (exit %d): %s'):format(result.code, (result.stderr or ''):sub(-2000)))
          end
          callback(doc, result.code)
        end)()
      end)
    end)
    timer = assert(uv.new_timer())
    timer:start(timeout, 0, function()
      stopped = 'Timed out; background process group stopped'
      kill(job)
    end)
    active = { job = job, stop = function() stopped = 'Background job stopped'; kill(job) end }
  end

  local function document(doc, code, kind)
    if not versions[doc.framework_version] or doc.schema_version ~= 1 or doc.exit_code ~= code then
      refuse('Expected Snektest 0.17.0 or 0.17.1.dev0, JSON schema 1 and matching process exit status')
    end
    if doc.kind ~= kind and doc.kind ~= 'error' then refuse('Unexpected report kind: ' .. text(doc.kind)) end
    return doc.kind == kind
  end

  local function collect(target, line, callback)
    process({ opts.python, '-B', bridge, target, tostring(line) }, function(doc, code)
      if code ~= 0 or not doc.rows then refuse(doc.error or 'Location collector failed') end
      callback(doc.rows)
    end)
  end

  local function idle()
    if active or terminal or picker then refuse('Another editor operation is active; use :SnekStop') end
  end

  local function frame(error_doc, path)
    -- JSON null decodes to the truthy vim.NIL, not a Lua table.
    if type(error_doc) ~= 'table' then return end
    for _, sub in ipairs(error_doc.exceptions or {}) do
      local found = frame(sub, path)
      if found then return found end
    end
    for i = #(error_doc.traceback or {}), 1, -1 do
      local item = error_doc.traceback[i]
      if item.file:sub(1, 1) == '/' and uv.fs_realpath(item.file) == path then return item.line end
    end
    local linked = type(error_doc.cause) == 'table' and error_doc.cause or error_doc.context
    return frame(linked, path)
  end

  local function show()
    local current = report or refuse('No completed report')
    local buf = panel(output_panel, 'snektest://output', current.lines, true)
    output_panel = buf
    local function jump(path, line, snapshot)
      saved(path, snapshot)
      local target = vim.fn.bufadd(path)
      vim.fn.bufload(target)
      local win = current.origin
      if not api.nvim_win_is_valid(win) or api.nvim_win_get_buf(win) == buf then
        win = api.nvim_open_win(target, true, { split = 'above', win = -1 })
      else
        api.nvim_set_current_win(win)
        api.nvim_win_set_buf(win, target)
      end
      api.nvim_win_set_cursor(win, { line, 0 })
    end
    local function navigate(failure)
      idle()
      local entry = current.entries[api.nvim_win_get_cursor(0)[1]] or refuse('Place cursor on a test result')
      local path, real = inside(file_part(entry.name))
      local snapshot = current.sources[entry.name] or refuse('No source snapshot for this result; run it again')
      saved(path, snapshot)
      if failure then
        local line = frame(entry.exception, real)
        for _, issues in ipairs({ entry.fixture_teardown_failures or {}, entry.background_failures or {} }) do
          for _, issue in ipairs(issues) do line = line or frame(issue.exception, real) end
        end
        if not line then refuse('No traceback location in the selected Python file; use d') end
        jump(path, line, snapshot)
      else
        local known = current.locations[entry.name]
        if known and type(known.line) == 'number' then jump(path, known.line, snapshot); return end
        collect(entry.name, 0, function(rows)
          if #rows ~= 1 or type(rows[1].line) ~= 'number' then refuse('No unique declaration location') end
          jump(path, rows[1].line, snapshot)
        end)
      end
    end
    vim.keymap.set('n', 'f', protected(function() navigate(true) end), { buffer = buf, desc = 'Failure line' })
    vim.keymap.set('n', 'd', protected(function() navigate(false) end), { buffer = buf, desc = 'Declaration' })
    vim.keymap.set('n', 'q', '<cmd>close<CR>', { buffer = buf, desc = 'Close output window' })
  end

  local function render(doc, sources, locations, origin, names)
    local lines = { ('Snektest %s | %s | exit %d | %s'):format(doc.framework_version, doc.kind, doc.exit_code, text(cwd)),
      'f: failure in this test file   d: declaration   q: close' }
    local entries = {}
    local function field(label, value)
      if type(value) ~= 'string' or value == '' then return end
      table.insert(lines, label .. ':')
      for _, line in ipairs(vim.split(value, '\n', { plain = true })) do table.insert(lines, '  ' .. text(line)) end
    end
    local function diagnostic(label, err)
      if type(err) == 'table' then
        field(label .. ' (' .. text(err.type) .. ')', err.message)
        for _, note in ipairs(err.notes or {}) do field('Note', note) end
      end
    end
    diagnostic('Error', doc.error)
    field('Collection output', doc.collection_output)
    field('Uncaptured output', doc.uncaptured_output)
    field('Session teardown output', doc.session_teardown_output)
    field('Run teardown output', doc.run_teardown_output)
    for _, key in ipairs({ 'session_teardown_failures', 'run_teardown_failures' }) do
      for _, issue in ipairs(doc[key] or {}) do diagnostic(key, issue.exception) end
    end
    if names and doc.kind == 'test_run' then
      local actual = vim.tbl_map(function(entry) return entry.name end, doc.tests)
      if not vim.deep_equal(actual, names) then
        sources = {}
        table.insert(lines, 'Selection changed since preview; navigation disabled for this run.')
      end
    end
    for _, entry in ipairs(doc.tests or {}) do
      table.insert(lines, '')
      local first = #lines + 1
      table.insert(lines, entry.status .. '  ' .. text(entry.name))
      field('Captured output', entry.captured_output)
      field('Function teardown output', entry.fixture_teardown_output)
      field('Reason', entry.reason)
      diagnostic('Exception', entry.exception)
      for _, key in ipairs({ 'fixture_teardown_failures', 'background_failures' }) do
        for _, issue in ipairs(entry[key] or {}) do diagnostic(key, issue.exception) end
      end
      for line = first, #lines do entries[line] = entry end
    end
    if doc.kind == 'test_run' and #doc.tests == 0 then table.insert(lines, 'No saved failures.') end
    report = { lines = lines, entries = entries, sources = sources, locations = locations, origin = origin }
    show()
    if api.nvim_win_is_valid(origin) then api.nvim_set_current_win(origin) end
  end

  local function execute(row, snapshot, origin, debug)
    saved(file_part(row.selector), snapshot)
    -- Keep identity, not old source locations, across editor reruns.
    last = { selector = row.selector, case_id = row.case_id }
    if debug then
      local buf = api.nvim_create_buf(false, true)
      vim.bo[buf].bufhidden = 'wipe'
      api.nvim_open_win(buf, true, { split = 'below', win = -1, height = 12 })
      local deadline = assert(uv.new_timer())
      local job = vim.fn.jobstart(cli('--no-json-output', '--no-cache', '--pdb', row.selector), {
        cwd = cwd,
        term = true,
        on_exit = function() deadline:close(); terminal = nil end,
      })
      if job <= 0 then deadline:close(); refuse('Could not open debugger PTY') end
      terminal = job
      deadline:start(120000, 0, vim.schedule_wrap(function()
        if terminal == job then vim.fn.jobstop(job) end
      end))
      vim.cmd.startinsert()
      return
    end
    process(cli('--json-output', '--capture-output', row.selector), function(doc, code)
      document(doc, code, 'test_run')
      render(doc, { [row.selector] = snapshot }, { [row.selector] = row }, origin, { row.selector })
    end)
  end

  local function nearest(debug)
    idle()
    local origin = api.nvim_get_current_win()
    local path = api.nvim_buf_get_name(0)
    local snapshot = saved(path)
    local line = api.nvim_win_get_cursor(origin)[1]
    collect(path, line, function(rows)
      saved(path, snapshot)
      if #rows == 0 then refuse('Cursor is not in a collected test or on a case registration') end
      if #rows == 1 then execute(rows[1], snapshot, origin, debug); return end
      local lines = { 'Select one exact case with <Enter>; q cancels' }
      for _, row in ipairs(rows) do table.insert(lines, '  ' .. text(row.selector)) end
      local buf, win = panel(nil, 'snektest://cases', lines, true)
      picker = buf
      vim.bo[buf].bufhidden = 'wipe'
      api.nvim_win_set_cursor(win, { 2, 0 })
      api.nvim_create_autocmd('BufWipeout', { buffer = buf, once = true, callback = function() picker = nil end })
      vim.keymap.set('n', 'q', '<cmd>close<CR>', { buffer = buf })
      vim.keymap.set('n', '<CR>', protected(function()
        local row = rows[api.nvim_win_get_cursor(0)[1] - 1]
        if not row then return end
        api.nvim_buf_delete(buf, { force = true })
        execute(row, snapshot, origin, debug)
      end), { buffer = buf })
    end)
  end

  local function failed()
    idle()
    local origin = api.nvim_get_current_win()
    -- Refuse pending workspace edits before --failed imports any historical target.
    for _, buf in ipairs(api.nvim_list_bufs()) do
      local path = api.nvim_buf_get_name(buf)
      if api.nvim_buf_is_loaded(buf) and path:sub(1, #cwd + 1) == cwd .. '/' and path:match('%.py$') then
        saved(path)
      end
    end
    process(cli('--json-output', '--capture-output', '--failed', '--collect-only'), function(preview, code)
      if not document(preview, code, 'collection') then render(preview, {}, {}, origin); return end
      local sources, names, files = {}, {}, {}
      for _, test in ipairs(preview.tests) do
        table.insert(names, test.name)
        local path = file_part(test.name)
        files[path] = files[path] or saved(path)
        sources[test.name] = files[path]
      end
      process(cli('--json-output', '--capture-output', '--failed'), function(doc, status)
        document(doc, status, 'test_run')
        render(doc, sources, {}, origin, names)
      end)
    end)
  end

  local function stop()
    if picker then api.nvim_buf_delete(picker, { force = true }) end
    if active then active.stop() end
    if terminal then vim.fn.jobstop(terminal) end
  end

  local function rerun()
    idle()
    local row = last or refuse('No previous exact editor selection')
    local snapshot = saved(file_part(row.selector))
    local origin = api.nvim_get_current_win()
    if type(row.case_id) == 'string' then
      -- A bracketed selector cannot widen; the CLI rejects a stale case ID.
      execute(row, snapshot, origin, false)
      return
    end
    process(cli('--json-output', '--capture-output', '--collect-only', row.selector), function(preview, code)
      if not document(preview, code, 'collection') then render(preview, {}, {}, origin); return end
      if #preview.tests ~= 1 or preview.tests[1].name ~= row.selector then
        refuse('Previous plain test is no longer an exact target; use :SnekNearest')
      end
      execute(row, snapshot, origin, false)
    end)
  end

  local commands = {
    SnekNearest = function() nearest(false) end,
    SnekDebug = function() nearest(true) end,
    SnekRerun = rerun,
    SnekFailed = failed,
    SnekOutput = show,
    SnekStop = stop,
  }
  for name, run in pairs(commands) do api.nvim_create_user_command(name, protected(run), {}) end
  api.nvim_create_autocmd('VimLeavePre', { once = true, callback = function()
    stop()
    if active then
      local job = active.job
      active = nil
      job:wait(1000)
    end
    if terminal then vim.fn.jobwait({ terminal }, 2500) end
  end })
end

return M
