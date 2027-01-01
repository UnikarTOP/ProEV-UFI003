// SPDX-License-Identifier: GPL-3.0-or-later
using System;
using System.Collections.Generic;
using System.Linq;
using System.IO;
using System.IO.Compression;
using System.Text;
using System.Text.RegularExpressions;
using System.Reflection;
using System.Diagnostics;
using System.Security.Principal;
using System.Runtime.InteropServices;
using System.Management;
using System.Net.NetworkInformation;
using System.Net.Sockets;

static class DriverSupport {
    [DllImport("newdev.dll",CharSet=CharSet.Unicode,SetLastError=true)]
    static extern bool UpdateDriverForPlugAndPlayDevices(IntPtr parent,string hardware,string inf,uint flags,out bool reboot);
    const string EDL=@"USB\VID_05C6&PID_9008";
    static string[] Values(object o){return o as string[] ?? new string[0];}
    static string Kind(string id,string[] compatible) {
        if(id==EDL)return "EDL";
        if(!Regex.IsMatch(id,@"^USB\\VID_(05C6|18D1)&PID_[A-F0-9]{4}(&MI_[0-9A-F]{2})?$"))return "";
        if(compatible.Any(x=>String.Equals(x,@"USB\Class_FF&SubClass_42&Prot_01",StringComparison.OrdinalIgnoreCase)))return "ADB";
        if(compatible.Any(x=>Regex.IsMatch(x,@"^USB\\Class_(E0&SubClass_01&Prot_03|EF&SubClass_04&Prot_01)$",RegexOptions.IgnoreCase)))return "NET";
        return "";
    }
    static string Match(string kind,string hw){
        using(var s=Assembly.GetExecutingAssembly().GetManifestResourceStream("driverMap"))
        using(var r=new StreamReader(s)){
            string line;
            while((line=r.ReadLine())!=null){
                var a=line.Split('|');
                if(a[0]==kind && a[1]==hw)return a[2];
            }
        }
        return null;
    }
    class Device {
        public string id,kind; public int code;
    }
    static List<Device> Detect(){
        var result=new List<Device>();
        using(var q=new ManagementObjectSearcher(@"SELECT HardwareID, CompatibleID, ConfigManagerErrorCode FROM Win32_PnPEntity WHERE Present=True AND PNPDeviceID LIKE 'USB%'" ))
        using(var list=q.Get()){
            foreach(ManagementObject row in list){
                var compatible=Values(row["CompatibleID"]);
                foreach(var h in Values(row["HardwareID"])){
                    string id=h.ToUpperInvariant(),kind=Kind(id,compatible);
                    if(kind=="")continue;
                    result.Add(new Device{id=id,kind=kind,code=Convert.ToInt32(row["ConfigManagerErrorCode"])});
                    break;
                }
            }
        }
        return result;
    }
    static List<string> Networks(){
        var matches=new List<string>();
        var adapters=NetworkInterface.GetAllNetworkInterfaces();
        using(var q=new ManagementObjectSearcher(@"SELECT GUID,PNPDeviceID FROM Win32_NetworkAdapter WHERE PNPDeviceID LIKE 'USB%' AND NetEnabled=True"))
        using(var list=q.Get()){
            foreach(ManagementObject row in list){
                if(!Regex.IsMatch(Convert.ToString(row["PNPDeviceID"]),@"^USB\\VID_(05C6|18D1)&PID_",RegexOptions.IgnoreCase))continue;
                foreach(var nic in adapters){
                    if(!String.Equals(nic.Id,Convert.ToString(row["GUID"]),StringComparison.OrdinalIgnoreCase) || nic.OperationalStatus!=OperationalStatus.Up)continue;
                    var ip=nic.GetIPProperties();
                    foreach(var gw in ip.GatewayAddresses)foreach(var a in ip.UnicastAddresses){
                        if(a.Address.AddressFamily!=AddressFamily.InterNetwork || gw.Address.AddressFamily!=AddressFamily.InterNetwork)continue;
                        matches.Add("NET|"+a.Address+"|"+gw.Address+"|"+ip.GetIPv4Properties().Index);
                    }
                }
            }
        }
        return matches;
    }
    public static string Inspect(){
        try{
            var devices=Detect();
            if(devices.GroupBy(d=>d.kind).Any(g=>g.Count()>1))return "AMBIGUOUS";
            foreach(string k in new[]{"EDL","ADB","NET"}){
                var d=devices.Find(a=>a.kind==k);
                if(d==null)continue;
                if(d.code==28)return "MISSING|"+k+"|"+d.id;
                if(d.code!=0)return "DRIVERERROR|"+k+"|"+d.code;
                if(k!="NET")return "PRESENT|"+k;
            }
            var networks=Networks();
            return networks.Count>1?"AMBIGUOUS":networks.Count==1?networks[0]:"NONE";
        }catch{return "UNAVAILABLE";}
    }
    static bool ExactMissing(string hw,string kind){
        var devices=Detect().Where(a=>a.kind==kind).ToList();
        return devices.Count==1 && devices[0].code==28 && devices[0].id==hw;
    }
    public static int Install(string kind,string hw){
        if(!new WindowsPrincipal(WindowsIdentity.GetCurrent()).IsInRole(WindowsBuiltInRole.Administrator))return 5;
        if(!ExactMissing(hw,kind))return 21;
        string inf=Match(kind,hw);
        if(inf==null)return WindowsUpdate(kind,hw);
        string folder=Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.Windows),"Temp","ProEV-"+Guid.NewGuid().ToString("N"));
        Directory.CreateDirectory(folder);
        try{
            using(var s=Assembly.GetExecutingAssembly().GetManifestResourceStream("drivers"))
            using(var z=new ZipArchive(s,ZipArchiveMode.Read))z.ExtractToDirectory(folder);
            if(!ExactMissing(hw,kind))return 21;
            bool restart;
            // INSTALLFLAG_NONINTERACTIVE, no force. Windows validates the original catalog.
            if(UpdateDriverForPlugAndPlayDevices(IntPtr.Zero,hw,Path.Combine(folder,inf),4,out restart))
                return restart?3010:0;
            if(!ExactMissing(hw,kind))return 21;
            return WindowsUpdate(kind,hw);
        }finally{
            if(Path.GetDirectoryName(folder)==Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.Windows),"Temp") &&
               Regex.IsMatch(Path.GetFileName(folder),"^ProEV-[a-f0-9]{32}$")){
                try{Directory.Delete(folder,true);}catch(IOException){}catch(UnauthorizedAccessException){}
            }
        }
    }
    static dynamic Com(string cls){return Activator.CreateInstance(Type.GetTypeFromProgID("Microsoft.Update."+cls,true));}
    static int WindowsUpdate(string kind,string hw){
        try{
            dynamic session=Com("Session");
            session.ClientApplicationID="ProEV UFI003";
            dynamic search=session.CreateUpdateSearcher();
            dynamic hits=search.Search("IsInstalled=0 and Type='Driver' and IsHidden=0").Updates;
            dynamic chosen=null;
            for(int i=0;i<hits.Count;i++){
                dynamic item=hits.Item(i);
                if(!String.Equals((string)item.DriverHardwareID,hw,StringComparison.OrdinalIgnoreCase))continue;
                string model=Convert.ToString(item.DriverModel);
                string expected=kind=="EDL"?"QDLoader.*9008":kind=="ADB"?"ADB":"RNDIS|Remote NDIS";
                if(!Regex.IsMatch(model,expected,RegexOptions.IgnoreCase))continue;
                if(!item.EulaAccepted || item.InstallationBehavior.CanRequestUserInput)continue;
                if(chosen==null || item.DriverVerDate>chosen.DriverVerDate)chosen=item;
            }
            if(chosen==null)return 22;
            dynamic selected=Com("UpdateColl");
            selected.Add(chosen);
            if(!chosen.IsDownloaded){
                dynamic dl=session.CreateUpdateDownloader();dl.Updates=selected;
                if((int)dl.Download().ResultCode!=2)return 23;
            }
            if(!ExactMissing(hw,kind))return 21;
            dynamic installer=session.CreateUpdateInstaller();
            installer.Updates=selected;installer.AllowSourcePrompts=false;
            dynamic result=installer.Install();
            if(result.RebootRequired)return 3010;
            return (int)result.ResultCode==2?0:24;
        }catch{return 25;}
    }
    public static string Repair(string request){
        try{
            string[] a=request.Split('|');
            if(a.Length!=3 || !Regex.IsMatch(a[1],"^(EDL|ADB|NET)$") || !Regex.IsMatch(a[2],@"^USB\\VID_(05C6|18D1)&PID_[0-9A-F]{4}(&MI_[0-9A-F]{2})?$"))return "26";
            if(!ExactMissing(a[2],a[1]))return "21";
            var si=new ProcessStartInfo(Assembly.GetExecutingAssembly().Location,"--driver "+a[1]+" "+a[2]);
            si.UseShellExecute=true;si.Verb="runas";si.WindowStyle=ProcessWindowStyle.Hidden;
            si.WorkingDirectory=Environment.SystemDirectory;
            using(var p=Process.Start(si)){p.WaitForExit();return p.ExitCode.ToString();}
        }catch(System.ComponentModel.Win32Exception e){return e.NativeErrorCode.ToString();}
        catch{return "26";}
    }
    public static bool Test(){
        return Match("EDL",EDL)=="qcser.inf" && Match("ADB",@"USB\VID_05C6&PID_9025&MI_01")=="android_winusb.inf"
            && Match("NET",@"USB\VID_05C6&PID_3225&MI_00")=="RNDIS_60.inf"
            && Match("ADB",EDL)==null && Kind(@"USB\VID_05C6&PID_9025&MI_01",new[]{@"USB\Class_FF&SubClass_42&Prot_01"})=="ADB"
            && Kind(@"USB\VID_05C6&PID_9025&MI_01",new string[0])=="";
    }
}
