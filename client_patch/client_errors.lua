-- [gf-offline] Client errors: client_errors.txt in the game folder, while client_errors.on is there (off otherwise).
-- The client sends its exceptions to Index/crashLog (ConnectionController.ProcessExceptionReport); one sent as the
-- game closes reaches the server empty, so each is written here first, with its stack trace. Only errors are kept
-- (exceptions, errors, asserts and the game's own "[Error]" lines): every log line slowed the game down.

do
	local ok, err = pcall(function()
		local dir = CS.UnityEngine.Application.dataPath .. "/../"
		if not CS.System.IO.File.Exists(dir .. "client_errors.on") then
			return
		end
		local util = require 'xlua.util'
		local path = dir .. "client_errors.txt"

		local function write(text)
			local f = io and io.open(path, "ab")
			if f then
				f:write(text)
				f:close()
			else
				local w = CS.System.IO.File.AppendText(path)
				w:Write(text)
				w:Close()
			end
		end

		local function wanted(condition, kind)
			local k = tostring(kind)
			return not (k:find("Log") or k:find("Warning")) or tostring(condition):find("%[Error%]") ~= nil
		end

		local good, e = pcall(util.hotfix_ex, CS.ConnectionController, "ProcessExceptionReport", function(condition, stack, kind)
			if wanted(condition, kind) then
				pcall(write, os.date("%Y-%m-%d %H:%M:%S ") .. tostring(kind) .. ": " .. tostring(condition) .. "\n" .. tostring(stack) .. "\n")
			end
			return CS.ConnectionController.ProcessExceptionReport(condition, stack, kind)
		end)
		if not good then
			GF_MOD_ERROR("client errors", e)
		end
	end)
	if not ok then
		GF_MOD_ERROR("client_errors", err)
	end
end
