// EXP-0017 kill test (EGV spec amendment "Q2 graph-coverage kill test"). Placeholders __X__ filled by coverage.py.
// For one labelled function: does any generic entry source flow (W1 request accessors, W2 entry-decorated function
// parameters, C1 CLI/env reads) reach its parameters or the arguments of calls on the fix-changed lines?
import io.shiftleft.codepropertygraph.generated.nodes._
import scala.concurrent.{Await, Future}
import scala.concurrent.duration._
import scala.concurrent.ExecutionContext.Implicits.global

def esc(s: String): String = s.flatMap {
  case '"' => "\\\""; case '\\' => "\\\\"; case '\n' => "\\n"; case '\r' => "\\r"; case '\t' => "\\t"
  case c if c < ' ' => f"\\u${c.toInt}%04x"; case c => c.toString
}
def q(s: String): String = "\"" + esc(s) + "\""
def base(c: Call): Option[Expression] =
  if (c.name == "<operator>.fieldAccess" || c.name == "<operator>.indexAccess") c.argument.argumentIndex(1).headOption
  else if (c.name.startsWith("<")) None
  else c.argument.argumentIndex(0).headOption
@annotation.tailrec
def rootedAtRequest(e: Expression): Boolean = e match {
  case i: Identifier => i.name == "request"
  case c: Call => base(c) match { case Some(b) => rootedAtRequest(b); case None => false }
  case _ => false
}
def line(n: CfgNode): Int = n.lineNumber.map(_.toInt).getOrElse(-1)

importCpg(__CPG__)
val root = __ROOT__
def rel(f: String): String = if (f == null) "" else if (f.startsWith(root + "/")) f.substring(root.length + 1) else f.stripPrefix("./")
val labelFile = __FILE__
val labelFunc = __FUNC__
val defLine = __DEFLINE__
val changed: Set[Int] = Set(__CHANGED__)
val w2: Set[(String, String)] = Set(__W2__)

val cands = cpg.method.nameExact(labelFunc).filter(x => rel(x.filename) == labelFile).l
val mOpt = cands.sortBy(m => math.abs(m.lineNumber.map(_.toInt).getOrElse(-99999) - defLine)).headOption
if (mOpt.isEmpty) { println("__PREFIX__{\"error\":\"LABEL_METHOD_NOT_FOUND\",\"n_candidates\":" + cands.size + "}") }
else {
  val m = mOpt.get
  val params = m.parameter.l.filterNot(p => p.name == "self" || p.name == "cls")
  val changedArgs = m.ast.isCall.l.filter(c => changed.contains(line(c)) && !c.name.startsWith("<operator>.assignment")).flatMap(_.argument.l)
  val targets: List[CfgNode] = (params ++ changedArgs).distinct
  val appMethods = cpg.method.filterNot(_.isExternal).filter(x => x.filename != null && x.filename.endsWith(".py")).l
  val allCalls = appMethods.flatMap(_.ast.isCall.l)
  val w1 = allCalls.filter(c => !c.name.startsWith("<") && base(c).exists(rootedAtRequest))
  val w2p = appMethods.filter(x => w2.contains((rel(x.filename), x.name))).flatMap(_.parameter.l.filterNot(p => p.name == "self" || p.name == "cls"))
  val cliNames = Set("parse_args", "parse_known_args", "getenv", "input")
  val c1 = allCalls.filter(c => cliNames.contains(c.name) || c.code.matches("^(sys\\.argv|os\\.environ)([\\[.(].*)?$"))
  val fam: Map[Long, String] = (w1.map(_.id -> "W1") ++ w2p.map(_.id -> "W2") ++ c1.map(_.id -> "C1")).toMap
  val srcs: List[CfgNode] = (w1 ++ w2p ++ c1).distinct
  println("__PREFIX__" + s"""{"method":${q(m.name)},"mline":${m.lineNumber.map(_.toInt).getOrElse(-1)},"n_targets":${targets.size},"n_params":${params.size},"n_changed_args":${changedArgs.size},"n_w1":${w1.size},"n_w2":${w2p.size},"n_c1":${c1.size}}""")
  val flowsOrErr: Either[String, List[Path]] =
    if (targets.isEmpty || srcs.isEmpty) Right(Nil)
    else try Right(Await.result(Future(targets.reachableByFlows(srcs.iterator).l), __TIMEOUT__.seconds))
    catch { case e: Throwable => Left(e.getClass.getSimpleName) }
  flowsOrErr match {
    case Left(err) => println("__PREFIX__{\"error\":\"FLOW_QUERY_FAILED\",\"detail\":" + q(err) + "}")
    case Right(flows) =>
      flows.take(200).foreach { p =>
        val els = p.elements.collect { case n: CfgNode => n }
        val s = els.head
        val files = els.map(n => rel(n.method.filename)).distinct
        println("__PREFIX__" + s"""{"flow":true,"family":${q(fam.getOrElse(s.id, "?"))},"src_file":${q(rel(s.method.filename))},"src_method":${q(s.method.name)},"src_line":${line(s)},"n_files":${files.size},"files":[${files.map(q).mkString(",")}],"len":${els.size}}""")
      }
      println("__PREFIX__{\"n_flows\":" + flows.size + "}")
      // call-graph reach (callers closure, <= 15 levels) to a method holding a source or a W2 entry function
      val srcMethods: Set[Long] = (w1 ++ c1).map(_.method.id).toSet ++ appMethods.filter(x => w2.contains((rel(x.filename), x.name))).map(_.id)
      var frontier = Set(m.id); var seen = Set(m.id); var depth = 0; var hit = srcMethods.contains(m.id); var hitDepth = if (hit) 0 else -1
      while (!hit && frontier.nonEmpty && depth < 15) {
        depth += 1
        val next = cpg.method.id(frontier.toSeq: _*).callIn.method.id.l.toSet -- seen
        seen ++= next; frontier = next
        if (next.exists(srcMethods.contains)) { hit = true; hitDepth = depth }
      }
      println("__PREFIX__" + s"""{"callgraph_reach":$hit,"callgraph_depth":$hitDepth,"callers_seen":${seen.size}}""")
  }
}
println("__PREFIX__{\"done\":true}")
