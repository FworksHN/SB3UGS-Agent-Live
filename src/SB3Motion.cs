// Change a single scalar field of an existing DynamicBone in a new SB3U copy.
using System;
using System.IO;
using System.Collections.Generic;
using System.Linq;
using System.Text;
using System.Globalization;
using System.Web.Script.Serialization;
using System.Security.Cryptography;
using SB3Utility;
using UnityPlugin;
internal class SB3Motion{
 static List<string> log=new List<string>();
 static void Need(bool b,string msg){if(!b)throw new InvalidOperationException(msg);}
 static string Hash(string path){
  using(var file=File.OpenRead(path))using(var sha=SHA256.Create())return BitConverter.ToString(sha.ComputeHash(file)).Replace("-","").ToLowerInvariant();
 }
 static Ufloat Find(Unity3dEditor ed,long id,string field){
  ed.GetAssetNames(false);
  var cab=ed.Parser.Cabinet;
  int idx=cab.Components.FindIndex(x=>x.pathID==id);
  Need(idx>=0&&cab.Components[idx].classID()==UnityClassID.MonoBehaviour,"Expected MonoBehaviour PathID");
  var mb=(MonoBehaviour)ed.LoadWhenNeeded(idx);
  var ptr=mb.m_MonoScript;
  Need(ptr.m_FileID==0,"Non-local MonoScript");
  int entry=cab.Components.FindIndex(x=>x.pathID==ptr.m_PathID);
  Need(entry>=0&&((MonoScript)ed.LoadWhenNeeded(entry)).m_ClassName=="DynamicBone","Expected local DynamicBone");
  var fields=mb.Parser.type.Members.OfType<Ufloat>().Where(x=>x.Name==field).ToArray();
  Need(fields.Length==1,"Field not found or ambiguous: "+field);
  return fields[0];
 }
 static object Run(string[] a) {
  Need(a.Length==5,"SB3Motion private-folder input-sha256 PathID field value");
  string folder=Path.GetFullPath(a[0]);string input=Path.Combine(folder,"source.unity3d");
  string dest=Path.Combine(folder,"abdata","chara","trial.unity3d");
  string tmp=Path.Combine(folder,"temp");
  Need(File.Exists(input)&&!Directory.Exists(Path.Combine(folder,"abdata")),"Require a fresh job directory");
  Need(Hash(input)==a[1],"Source digest mismatch");
  Directory.CreateDirectory(tmp);Environment.SetEnvironmentVariable("TEMP",tmp);Environment.SetEnvironmentVariable("TMP",tmp);
  long id=Int64.Parse(a[2],CultureInfo.InvariantCulture);string field=a[3];
  Need(new[]{"m_Damping","m_Elasticity","m_Stiffness","m_Inert","m_Radius"}.Contains(field),"Unsupported field");
  float v=Single.Parse(a[4],CultureInfo.InvariantCulture);
  Need(v>=0f&&v<=1f,"Value must lie within [0,1]");
  float old;
  using(var editor=new Unity3dEditor(new UnityParser(input))){
   var node=Find(editor,id,field);old=node.Value;
   Need(v!=old,"No change");
   node.Value=v;
   editor.RenameCabinet(0,"CAB-"+Guid.NewGuid().ToString("N"));
   Directory.CreateDirectory(Path.GetDirectoryName(dest));
   editor.SaveUnity3d(dest,false,".unit-y3d",false,false,-1,0,0);
  }
  Need(Hash(input)==a[1]&&File.Exists(dest),"Output missing or input changed");
  using(var again=new Unity3dEditor(new UnityParser(dest)))Need(Find(again,id,field).Value==v,"Reopen mismatch");
  return new{pathID=id.ToString(CultureInfo.InvariantCulture),field=field,before=old,after=v,sha256=Hash(dest)};
 }
 [STAThread] public static int Main(string[] args){
  Console.OutputEncoding=new UTF8Encoding(false);
  System.Threading.Thread.CurrentThread.CurrentCulture=CultureInfo.InvariantCulture;
  Report.Log+=delegate(string s){log.Add(s);};
  var stdout=Console.Out;var saved=new StringWriter();Console.SetOut(saved);
  object result=null;string error=null;
  try{result=Run(args);}catch(Exception e){error=e.ToString();}
  stdout.WriteLine(new JavaScriptSerializer().Serialize(new{ok=error==null,result=result,log=log,errors=error==null?new string[0]:new[]{error},console=saved.ToString()}));
  return error==null?0:1;
 }
}
