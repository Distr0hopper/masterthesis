# Test component of the fault injection (fault-injection/README.md). It does no real
# processing: it only declares the port and format that one injection case needs, and it
# runs with any CWL runner without a container.
cwlVersion: v1.2
class: CommandLineTool
label: EO Test Produce String JS
doc: Like Produce String, but trims the string with a JavaScript expression - valid CWL that needs Node.js to validate (X10).
requirements:
  InlineJavascriptRequirement: {}
baseCommand: [sh, -c]
arguments: ["echo placeholder > text.txt"]
inputs: []
outputs:
  text:
    type: string
    outputBinding:
      glob: text.txt
      loadContents: true
      outputEval: $(self[0].contents.trim())
